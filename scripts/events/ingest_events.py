#!/usr/bin/env python3
"""Event Feed v1: structured sources -> normalized event candidates in proposals/events/latest.json. No LLM.
Sources: NHC CurrentStorms.json (active tropical cyclones), NASA EONET v3 (open natural events, 3-day window).
Severity is a rules table (0..5), good enough to rank candidates; editorial judgment comes later."""
import json
import math
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "proposals" / "events"
NHC_URL = "https://www.nhc.noaa.gov/CurrentStorms.json"
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&days=3&limit=300"
KEEP = 40
EONET_TYPES = {"severeStorms": ("severe_storm", 2.5), "volcanoes": ("volcano", 3.0), "dustHaze": ("dust", 2.5),
               "wildfires": ("wildfire", 2.0), "seaLakeIce": ("sea_ice", 1.0), "waterColor": ("water_color", 1.0),
               "floods": ("flood", 1.0), "snow": ("snow", 1.0), "tempExtremes": ("temperature", 0.5)}
NHC_CLASS = {"HU": ("Hurricane", 4.0), "MH": ("Major Hurricane", 4.5), "TS": ("Tropical Storm", 3.0), "STS": ("Subtropical Storm", 3.0),
             "TD": ("Tropical Depression", 2.0), "STD": ("Subtropical Depression", 2.0), "PTC": ("Potential Tropical Cyclone", 2.0)}

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "satellite-wallpaper/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def parse_time(s):
    if not s: return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))

def normalize_nhc(payload, now):
    out = []
    for s in payload.get("activeStorms", []) or []:
        lat, lon = s.get("latitudeNumeric"), s.get("longitudeNumeric")
        if lat is None or lon is None: continue
        cls = (s.get("classification") or "").upper()
        label, base = NHC_CLASS.get(cls, (cls or "Storm", 2.0))
        try: kt = float(s.get("intensity") or 0)
        except ValueError: kt = 0.0
        adv = s.get("publicAdvisory") if isinstance(s.get("publicAdvisory"), dict) else {}
        out.append({"id": f"nhc:{s.get('id') or s.get('name')}", "type": "tropical_cyclone", "lat": float(lat), "lon": float(lon),
                    "updated_at": s.get("lastUpdate"), "severity": round(base + min(kt, 150) / 150, 2), "source": "NHC",
                    "headline": f"{label} {s.get('name', '')}".strip(),
                    "description": f"{label} {s.get('name', '')}: {int(kt)} kt winds, {s.get('pressure', '?')} mb, moving {s.get('movementDir', '?')} at {s.get('movementSpeed', '?')} kt.",
                    "url": adv.get("url")})
    return out

def normalize_eonet(payload, now):
    out = []
    for e in payload.get("events", []) or []:
        typ = base = None
        for c in e.get("categories", []) or []:
            if c.get("id") in EONET_TYPES: typ, base = EONET_TYPES[c["id"]]; break
        if not typ: continue
        geoms = e.get("geometry") or []
        if not geoms: continue
        g = geoms[-1]; coords = g.get("coordinates")
        try:
            if g.get("type") == "Point": lon, lat = float(coords[0]), float(coords[1])
            else:
                ring = coords[0]; lon = sum(p[0] for p in ring) / len(ring); lat = sum(p[1] for p in ring) / len(ring)
        except (TypeError, IndexError, ZeroDivisionError):
            continue
        upd = parse_time(g.get("date"))
        if upd and now - upd > timedelta(days=3): continue
        fresh = 0.5 if upd and now - upd < timedelta(hours=24) else 0.0
        out.append({"id": f"eonet:{e.get('id')}", "type": typ, "lat": lat, "lon": lon, "updated_at": g.get("date"),
                    "severity": round(base + fresh, 2), "source": "EONET", "headline": e.get("title") or typ,
                    "description": e.get("description") or "", "url": e.get("link")})
    return out

def merge(nhc, eonet, keep=KEEP):
    kept = list(nhc)
    for ev in eonet:
        if ev["type"] == "severe_storm" and any(km(ev["lat"], ev["lon"], n["lat"], n["lon"]) < 300 for n in nhc):
            continue  # same storm, NHC has the better record
        kept.append(ev)
    kept.sort(key=lambda e: -e["severity"])
    return kept[:keep]

def main():
    now = datetime.now(timezone.utc); OUT.mkdir(parents=True, exist_ok=True)
    status, nhc, eonet = {}, [], []
    for name, url, fn in (("nhc", NHC_URL, normalize_nhc), ("eonet", EONET_URL, normalize_eonet)):
        try:
            data = fn(fetch(url), now); status[name] = {"ok": True, "count": len(data)}
            if name == "nhc": nhc = data
            else: eonet = data
        except Exception as ex:  # a dead source must never stop the cycle
            status[name] = {"ok": False, "error": f"{type(ex).__name__}: {ex}"[:200]}
    events = merge(nhc, eonet)
    doc = {"fetched_at": now.isoformat(timespec="seconds"), "sources": status, "events": events}
    (OUT / "latest.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    (OUT / f"{now.strftime('%Y-%m-%dT%H')}.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(f"[EVENTS] " + " | ".join(f"{k} {'ok' if v['ok'] else 'FAILED'} {v.get('count', v.get('error', ''))}" for k, v in status.items()) + f" | kept {len(events)}")
    for e in events[:8]:
        print(f"  {e['severity']:>4}  {e['type']:<17} {e['lat']:6.1f},{e['lon']:7.1f}  {e['headline']}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
