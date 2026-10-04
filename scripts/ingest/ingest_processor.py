#!/usr/bin/env python3
"""Watched-folder ingest: qualify images from ingest/inbox into the static corpus."""
import argparse, csv, hashlib, json, math, re, shutil, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CFG = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
STATIC_ROOT = ROOT / CFG["paths"]["static_root"]   # absolute values pass through unchanged
INBOX = ROOT / "ingest" / "inbox"
QUAR = ROOT / "ingest" / "quarantine"
LEDGER = ROOT / "ingest" / "ledger.json"
GAZ = ROOT / "config" / "places_seed_geocoded.csv"
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MIN_DIM = 1080

def solar_altitude(lat, lon, dt_utc):
    d = dt_utc - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
    n = d.days + d.seconds / 86400
    L = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * n) % 24
    lst = (gmst + lon / 15) % 24
    ha = math.radians((lst * 15 - math.degrees(ra)) % 360)
    alt = math.asin(math.sin(math.radians(lat)) * math.sin(dec)
                    + math.cos(math.radians(lat)) * math.cos(dec) * math.cos(ha))
    return math.degrees(alt)

def band_from_solar(lat, lon, dt_utc):
    a1 = solar_altitude(lat, lon, dt_utc)
    a2 = solar_altitude(lat, lon, dt_utc + timedelta(minutes=15))
    rising = a2 > a1
    if a1 < -6: return "night", a1
    if rising:  return ("morning" if a1 < 35 else "afternoon"), a1
    return ("afternoon" if a1 >= 20 else "evening"), a1

def _to_deg(v, ref):
    try:
        out = float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
        return -out if ref in ("S", "W") else out
    except Exception:
        return None

def read_exif(path):
    from PIL import Image
    lat = lon = taken = None
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            raw = ex.get(36867) or ex.get(306)
            if raw:
                try: taken = datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S")
                except ValueError: taken = None
            off = ex.get(36881) or ex.get(36880)   # OffsetTimeOriginal / OffsetTime, e.g. "-04:00"
            if taken is not None and off and re.match(r"^[+-]\d{2}:\d{2}$", str(off)):
                sign = 1 if str(off)[0] == "+" else -1
                hh, mm = int(str(off)[1:3]), int(str(off)[4:6])
                taken = taken.replace(tzinfo=timezone(sign * timedelta(hours=hh, minutes=mm)))
            try: gps = ex.get_ifd(34853)
            except Exception: gps = {}
            if gps:
                lat = _to_deg(gps.get(2), str(gps.get(1, "")))
                lon = _to_deg(gps.get(4), str(gps.get(3, "")))
    except Exception:
        pass
    return lat, lon, taken

def load_gazetteer():
    if not GAZ.exists(): return []
    with GAZ.open(encoding="utf-8", errors="replace") as f:
        rows = list(csv.DictReader(f))
    if not rows: return []
    keys = {k.lower(): k for k in rows[0].keys() if k}
    name_k = next((keys[k] for k in keys if "place" in k or "name" in k or "city" in k), None)
    lat_k = next((keys[k] for k in keys if "lat" in k), None)
    lon_k = next((keys[k] for k in keys if "lon" in k or "lng" in k), None)
    if not (name_k and lat_k and lon_k): return []
    out = []
    for r in rows:
        try:
            nm = (r[name_k] or "").strip()
            if len(nm) >= 4: out.append((nm.lower(), nm, float(r[lat_k]), float(r[lon_k])))
        except (ValueError, TypeError): continue
    return sorted(out, key=lambda t: -len(t[0]))

def gazetteer_match(fname, gaz):
    text = re.sub(r"[_\-]+", " ", fname.lower())
    for low, nm, la, lo in gaz:
        if low in text: return nm, la, lo
    return None

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

def quarantine(path, reason, dry):
    print(f"[QUAR] {path.name}: {reason}")
    if dry: return
    QUAR.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(QUAR / path.name))
    with (ROOT / "ingest" / "quarantine.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat()}\t{path.name}\t{reason}\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed-ledger", action="store_true")
    args = ap.parse_args()
    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}

    if args.seed_ledger:
        n = 0
        for band in STATIC_ROOT.iterdir():
            if not band.is_dir(): continue
            for f in band.iterdir():
                if f.suffix.lower() in IMG_EXT:
                    ledger[sha256(f)] = f"{band.name}/{f.name}"; n += 1
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(ledger, indent=1), encoding="utf-8")
        print(f"[ OK ] ledger seeded with {n} corpus images"); return 0

    INBOX.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    gaz = load_gazetteer()
    print(f"[INFO] gazetteer entries: {len(gaz)}")
    files = [f for f in INBOX.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT]
    print(f"[INFO] inbox: {len(files)} candidate(s)")
    admitted = 0
    for f in sorted(files):
        try:
            with Image.open(f) as im: w, h = im.size
        except Exception as e:
            quarantine(f, f"unreadable: {e}", args.dry_run); continue
        if max(w, h) < MIN_DIM:
            quarantine(f, f"too_small {w}x{h}", args.dry_run); continue
        digest = sha256(f)
        if digest in ledger:
            print(f"[DUP ] {f.name} == {ledger[digest]}")
            if not args.dry_run: f.unlink()
            continue
        lat, lon, taken = read_exif(f)
        match_level, place = "", ""
        if lat is not None and lon is not None:
            match_level = "exif_gps"
        else:
            m = gazetteer_match(f.stem, gaz)
            if m: place, lat, lon = m; match_level = "gazetteer"
        if lat is None:
            quarantine(f, "needs_vision: no gps, no gazetteer match", args.dry_run); continue
        if taken is None:
            quarantine(f, "needs_vision: coords ok, no timestamp", args.dry_run); continue
        if taken.tzinfo is not None:
            utc = taken.astimezone(timezone.utc); tz_known = True
        else:
            # zone unknown: solar-time approximation only; band confidence drops, visual read should win
            utc = (taken - timedelta(hours=lon / 15)).replace(tzinfo=timezone.utc); tz_known = False
        band, solar_alt = band_from_solar(lat, lon, utc)
        sidecar = {"place": place, "lat": round(lat, 5), "lon": round(lon, 5), "region": "",
            "time_band": band, "match_level": match_level, "source": "inbox",
            "confidence": ("high" if match_level == "exif_gps" else "medium") if tz_known else "low",
            "tz_known": tz_known,
            "band_source": "solar", "solar_alt_deg": round(solar_alt, 1),
            "orientation": "portrait" if h > w else "landscape",
            "sha256": digest, "ingested_at": datetime.now().isoformat(timespec="seconds")}
        dest = STATIC_ROOT / band / f.name
        print(f"[ADMIT] {f.name} -> {band}/ ({match_level}, alt {sidecar['solar_alt_deg']})")
        if not args.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dest))
            dest.with_suffix(dest.suffix + ".json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
            ledger[digest] = f"{band}/{f.name}"
        admitted += 1
    if not args.dry_run:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(ledger, indent=1), encoding="utf-8")
    print(f"[DONE] admitted {admitted}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
