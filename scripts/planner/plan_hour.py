#!/usr/bin/env python3
"""Editorial planner. plan() is pure: reads catalog/config/lessons/state + a clock, returns a proposal.
Never writes viewing history. Writes proposal files only. --apply stages views_config.proposed.json.
Usage: python scripts/planner/plan_hour.py [--now ISO_UTC] [--state PATH] [--apply]
"""
import argparse, json, math, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from config.config_loader import canonicalize

# ---------- loading (pure inputs) ----------
def load_inputs(state_path=None):
    cfg = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
    cat = json.loads((ROOT / "config" / "rammb_catalog.json").read_text(encoding="utf-8"))
    lessons = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "config" / "lessons").glob("*.json")}
    sp = Path(state_path) if state_path else ROOT / "config" / "planner_state.json"
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {"displayed": [], "completed_lessons": []}
    return cfg, cat, lessons, state

# ---------- solar / geometry ----------
def solar_altitude(lat, lon, dt_utc):
    d = dt_utc - datetime(2000, 1, 1, 12, tzinfo=timezone.utc); n = d.days + d.seconds / 86400
    L = (280.460 + 0.9856474 * n) % 360; g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)); eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam)); dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * n) % 24; lst = (gmst + lon / 15) % 24
    ha = math.radians((lst * 15 - math.degrees(ra)) % 360)
    return math.degrees(math.asin(math.sin(math.radians(lat)) * math.sin(dec) + math.cos(math.radians(lat)) * math.cos(dec) * math.cos(ha)))

def illum(lat, lon, now):
    a = solar_altitude(lat, lon, now)
    return ("day" if a > 6 else "twilight" if a > -6 else "night"), round(a, 1)

def gc_deg(lat1, lon1, lat2, lon2):
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    return math.degrees(math.acos(min(1, max(-1, math.sin(la1)*math.sin(la2) + math.cos(la1)*math.cos(la2)*math.cos(lo1-lo2)))))

def fp_center(fp):
    if fp["type"] == "disk": return (0.0, fp["center_lon"]) if fp.get("center_lon") is not None else None
    if fp["type"] == "bbox": return (fp["lat"][0]+fp["lat"][1])/2, (fp["lon"][0]+fp["lon"][1])/2
    if fp["type"] == "point": return fp["lat"], fp["lon"]
    return None

def fp_corners(fp):
    if fp["type"] == "bbox":
        return [(la, lo) for la in fp["lat"] for lo in fp["lon"]]
    c = fp_center(fp)
    return [c] if c else []

def fp_illum(fp, now):
    """Illumination over the focus region: day/night if all sample points agree, else mixed."""
    pts = fp_corners(fp)
    if not pts: return "unknown"
    states = {illum(la, lo, now)[0] for la, lo in pts}
    if fp["type"] == "disk": return "mixed"          # a full disk always spans day and night
    return states.pop() if len(states) == 1 else "mixed"

def covers(fp, lat, lon, margin_deg=8.0):
    if fp["type"] == "disk" and fp.get("center_lon") is not None:
        return gc_deg(lat, lon, 0.0, fp["center_lon"]) <= fp["max_angle_deg"] - margin_deg
    if fp["type"] == "bbox":
        return fp["lat"][0] <= lat <= fp["lat"][1] and fp["lon"][0] <= lon <= fp["lon"][1]
    return False

# ---------- helpers ----------
def recently(state, kind, key, now, hours):
    cutoff = now - timedelta(hours=hours)
    return any(s["kind"] == kind and s["key"] == key and datetime.fromisoformat(s["at"]) > cutoff for s in state.get("displayed", []))

def product_ok(sat, seck, pk, region_illum):
    sec = sat["sectors"][seck]; p = sat["products"].get(pk)
    if not p or pk not in sec["available_products"]: return False
    if p["daytime_only"] and region_illum != "day": return False
    return True

def spec(cat, cfg, sk, seck, pk, frames, step_min):
    sat = cat["satellites"][sk]; fps = float(cfg.get("views", {}).get(pk, {}).get("fps", cfg.get("defaults", {}).get("fps", 2.0)))
    key = canonicalize(f"{sat['title']}_{sat['sectors'][seck]['title']}_{sat['products'][pk]['title']}")
    return {"satellite": sk, "sector": seck, "product": pk, "num": frames, "step_min": step_min,
            "frames": frames, "window_min": frames * step_min, "loop_seconds": round(frames / fps, 1),
            "titles": {"sat": sat["title"], "sec": sat["sectors"][seck]["title"], "im": sat["products"][pk]["title"]},
            "view_key": key}

def caption_from_product(cat, sk, pk, why, claim="measures", lesson=None):
    p = cat["satellites"][sk]["products"][pk]
    return {"headline": p["title"], "body": p["description"][:400], "why_now": why, "claim_level": claim,
            "sources": [p["guide_url"]] if p["guide_url"] else [], "lesson_id": lesson}

# ---------- candidate generation ----------
def home_candidates(cat, cfg, state, now):
    home = cfg["home"]; out = []
    for sk, sat in cat["satellites"].items():
        for seck, sec in sat["sectors"].items():
            fp = sec["footprint"]
            if not covers(fp, home["lat"], home["lon"]): continue
            if not product_ok(sat, seck, "geocolor", fp_illum(fp, now)): continue
            detail = 2 if fp["type"] == "bbox" else 1                       # regional sector gives detail, disk gives context
            key = f"{sk}/{seck}"
            novelty = 0 if recently(state, "view", key, now, cfg["planner"]["family_cooldown_hours"]) else 2
            out.append({"sk": sk, "seck": seck, "score": detail + novelty, "key": key, "fp": fp})
    return sorted(out, key=lambda c: (-c["score"], c["key"]))

def lesson_candidates(cat, cfg, lessons, state, now, home_sk, home_seck):
    sat = cat["satellites"][home_sk]; fp = sat["sectors"][home_seck]["footprint"]
    region_illum = fp_illum(fp, now); done = set(state.get("completed_lessons", [])); out = []
    for lid, ls in lessons.items():
        if recently(state, "lesson", lid, now, cfg["planner"]["lesson_cooldown_hours"]): continue
        if any(pr not in done for pr in ls.get("prerequisites", [])): continue
        req = ls["constraints"].get("illumination", "any")
        if req != "any" and region_illum not in (req, "mixed"): continue
        if "terminator" in ls.get("requires", []) and region_illum != "mixed": continue
        if not all(product_ok(sat, home_seck, o["product"], region_illum) for o in ls["observations"]): continue
        out.append(ls)
    return sorted(out, key=lambda l: (l["level"], l["lesson_id"]))

def event_candidates(cat, cfg, state, now):
    """Mesoscale sectors are eligible only when a time-specific position is known. None are resolved yet."""
    known = state.get("meso_positions", {})
    out = []
    for sk, sat in cat["satellites"].items():
        for seck, sec in sat["sectors"].items():
            if sec["footprint"]["type"] != "roaming": continue
            pos = known.get(f"{sk}/{seck}")
            if not pos: continue
            out.append({"sk": sk, "seck": seck, "fp": pos, "key": f"{sk}/{seck}"})
    return out

EXPLORE_PREFS = [("water_vapor", "band_08"), ("rgb_composite", "rgb_air_mass"), ("longwave_ir", "band_13"),
                 ("rgb_composite", "awips_dust"), ("true_color_blend", "geocolor")]

def exploration_candidates(cat, cfg, state, now, exclude_sat):
    out = []; cool = cfg["planner"]["family_cooldown_hours"]
    for sk, sat in cat["satellites"].items():
        if sk == exclude_sat: continue
        for seck, sec in sat["sectors"].items():
            fp = sec["footprint"]
            if fp["type"] not in ("disk", "bbox") or fp_center(fp) is None: continue
            ri = fp_illum(fp, now)
            for fam, pk in EXPLORE_PREFS:
                if not product_ok(sat, seck, pk, "day" if ri == "mixed" else ri): continue
                key = f"{sk}/{seck}/{pk}"
                score = (0 if recently(state, "family", fam, now, cool) else 2) + (0 if recently(state, "satellite", sk, now, cool) else 1) + (1 if ri == "day" else 0)
                out.append({"sk": sk, "seck": seck, "pk": pk, "fam": fam, "illum": ri, "score": score, "key": key, "fp": fp})
    return sorted(out, key=lambda c: (-c["score"], c["key"]))

# ---------- budget ----------
def reconcile(items, hour_minutes, min_item):
    """Fill the hour exactly: proportional to weights, enforce minimum, fix rounding on the largest item."""
    if not items: return items
    total_w = sum(i["_w"] for i in items)
    for i in items: i["duration_min"] = max(min_item, int(round(hour_minutes * i["_w"] / total_w)))
    diff = hour_minutes - sum(i["duration_min"] for i in items)
    big = max(items, key=lambda i: i["duration_min"])
    big["duration_min"] = max(min_item, big["duration_min"] + diff)
    for i in items: i.pop("_w", None)
    return items

# ---------- plan (pure) ----------
def plan(now, cfg, cat, lessons, state):
    home = cfg["home"]; b = cfg["planner"]["budget"]; PL = cfg["planner"]
    items, unfilled = [], []
    h_state, h_alt = illum(home["lat"], home["lon"], now)
    home_focus = {"type": "point", "lat": home["lat"], "lon": home["lon"], "radius_km": 1500}

    hc = home_candidates(cat, cfg, state, now)
    if hc:
        c = hc[0]; sat = cat["satellites"][c["sk"]]
        items.append({"role": "home", "_w": b["home"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], "geocolor", 60, 10),
            "reason": f"{sat['title']} / {sat['sectors'][c['seck']]['title']} covers {home['label']} ({'regional detail' if c['fp']['type']=='bbox' else 'hemispheric context'}); "
                      f"home is in {h_state} (sun {h_alt} deg); {len(hc)} covering candidates, this one scored highest on detail+novelty.",
            "lesson_id": None, "focus": home_focus, "statics_policy": "focus", "group_id": None, "sync_policy": None,
            "caption": caption_from_product(cat, c["sk"], "geocolor", f"Home view over {home['label']}.")})
        home_sk, home_seck = c["sk"], c["seck"]
    else:
        unfilled.append("home: no sector covers home"); home_sk = home_seck = None

    lc = lesson_candidates(cat, cfg, lessons, state, now, home_sk, home_seck) if home_sk else []
    if lc and len(lc[0]["observations"]) == 1 and items and items[0]["role"] == "home" \
            and lc[0]["observations"][0]["product"] == "geocolor":
        # single-observation lesson on the home product: annotate the home view instead of duplicating it
        ls = lc[0]; h = items[0]
        h["_w"] += b["education"]; h["lesson_id"] = ls["lesson_id"]; h["group_id"] = f"lesson:{ls['lesson_id']}"
        h["reason"] += f" Carries lesson '{ls['title']}' (level {ls['level']}) as its annotation rather than a separate slot."
        h["caption"] = {"headline": ls["title"], "body": ls["narration"].get("A", ls["narration"]["intro"]),
                        "why_now": "Home view doubles as the level-1 lesson.", "claim_level": ls["claim_level"],
                        "sources": ls["sources"], "lesson_id": ls["lesson_id"]}
    elif lc:
        ls = lc[0]; gid = f"lesson:{ls['lesson_id']}"
        for o in ls["observations"]:
            items.append({"role": "education", "_w": b["education"] / len(ls["observations"]),
                "observation_spec": spec(cat, cfg, home_sk, home_seck, o["product"], 60, 10),
                "reason": f"Lesson '{ls['title']}' (level {ls['level']}), role {o['role']}: {ls['objective']} Group {gid}: same sector, same frame window, fetched in one cycle.",
                "lesson_id": ls["lesson_id"], "focus": home_focus, "statics_policy": "focus",
                "group_id": gid, "sync_policy": "same_fetch_cycle",
                "caption": {"headline": ls["title"], "body": ls["narration"].get(o["role"], ls["narration"]["intro"]),
                            "why_now": f"Education slot; {len(lc)} eligible lessons, lowest level first.",
                            "claim_level": ls["claim_level"], "sources": ls["sources"], "lesson_id": ls["lesson_id"]}})
    else:
        unfilled.append("education: no eligible lesson (prerequisites, cooldown, illumination, or products)")

    ec = event_candidates(cat, cfg, state, now)
    if ec:
        c = ec[0]
        items.append({"role": "event", "_w": b["events"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], "geocolor", 60, 1),
            "reason": f"Mesoscale sector with a resolved position at {c['fp']}; attention signal from forecasters, not a confirmed event.",
            "lesson_id": None, "focus": c["fp"], "statics_policy": "hold_previous", "group_id": None, "sync_policy": None,
            "caption": caption_from_product(cat, c["sk"], "geocolor", "Forecasters have this sector at 1-minute cadence.", claim="consistent_with")})
    else:
        unfilled.append("event: no mesoscale sector with a known position; share redistributed")

    xc = exploration_candidates(cat, cfg, state, now, home_sk)
    if xc:
        c = xc[0]; sat = cat["satellites"][c["sk"]]
        items.append({"role": "exploration", "_w": b["exploration"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], c["pk"], 60, 10),
            "reason": f"{sat['title']} / {sat['sectors'][c['seck']]['title']} in {c['illum']}; family '{c['fam']}' and this satellite not shown within cooldown; {len(xc)} candidates ranked by novelty then daylight.",
            "lesson_id": None, "focus": c["fp"], "statics_policy": "contrast", "group_id": None, "sync_policy": None,
            "caption": caption_from_product(cat, c["sk"], c["pk"], "Exploration slot: a different hemisphere, a different instrument.")})
    else:
        unfilled.append("exploration: no eligible candidate")

    items = reconcile(items, PL["hour_minutes"], PL["min_item_minutes"])
    local = now.astimezone()
    return {"proposal_id": local.strftime("%Y-%m-%dT%H"), "generated_at_local": local.isoformat(timespec="seconds"),
            "now_utc": now.isoformat(), "home": home, "budget": b, "items": items,
            "held_from_previous": [], "unfilled": unfilled, "status": "dry-run"}

def render_md(prop):
    lines = [f"# Satellite program {prop['proposal_id']}  ({prop['status']})", f"Home: {prop['home']['label']}   now_utc: {prop['now_utc']}", ""]
    for it in prop["items"]:
        s = it["observation_spec"]; t = s["titles"]
        lines += [f"## {it['role'].upper()}  display {it['duration_min']} min  |  window {s['window_min']} min ({s['frames']} frames @ {s['step_min']} min)  |  loop {s['loop_seconds']} s",
                  f"{t['sat']} / {t['sec']} / {t['im']}", f"Why: {it['reason']}", f"Statics: {it['statics_policy']}" + (f"   Group: {it['group_id']}" if it.get("group_id") else "")]
        c = it.get("caption") or {}
        if c: lines.append(f"Caption [{c.get('claim_level','')}]: {c.get('headline','')}  ({c.get('why_now','')})")
        lines.append("")
    if prop["unfilled"]: lines += ["Unfilled:"] + [f"  - {u}" for u in prop["unfilled"]]
    return "\n".join(lines)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", help="ISO UTC clock for reproducible runs"); ap.add_argument("--state"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now).astimezone(timezone.utc) if a.now else datetime.now(timezone.utc)
    cfg, cat, lessons, state = load_inputs(a.state)
    prop = plan(now, cfg, cat, lessons, state)
    import jsonschema
    jsonschema.validate(prop, json.loads((ROOT / "config" / "schemas" / "hourly_proposal.schema.json").read_text(encoding="utf-8")))
    out = ROOT / "proposals"; out.mkdir(exist_ok=True)
    if a.apply:
        views, seen = [], set()
        for it in prop["items"]:
            s = it["observation_spec"]; k = (s["titles"]["sat"], s["titles"]["sec"], s["titles"]["im"])
            if k in seen: continue
            seen.add(k); views.append({"sat": k[0], "sec": k[1], "im": k[2], "num": str(s["frames"]), "step": f"{s['step_min']} min"})
        (ROOT / "config" / "views_config.proposed.json").write_text(json.dumps(views, indent=2), encoding="utf-8")
        prop["status"] = "staged"
    (out / f"{prop['proposal_id']}.json").write_text(json.dumps(prop, indent=2), encoding="utf-8")
    (out / "latest.md").write_text(render_md(prop), encoding="utf-8")
    print(render_md(prop))
    print("[STAGED] config/views_config.proposed.json written; production views_config untouched" if a.apply else "[DRY-RUN] no state written, no config touched")
    return 0

if __name__ == "__main__":
    sys.exit(main())
