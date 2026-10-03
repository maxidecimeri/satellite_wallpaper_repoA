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
    fh = ROOT / "config" / "fetch_health.json"  # written by prepare_program
    state.setdefault("fetch_failures", json.loads(fh.read_text(encoding="utf-8")).get("failures", []) if fh.exists() else [])
    ev = ROOT / "proposals" / "events" / "latest.json"  # written by scripts/events/ingest_events.py
    state.setdefault("events", json.loads(ev.read_text(encoding="utf-8")).get("events", []) if ev.exists() else [])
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

def sample_points(fp):
    """Sample the footprint: disk = center + rings at 40 and 70 deg; bbox = 3x3 grid; point = itself."""
    if fp["type"] == "disk":
        c = fp_center(fp)
        if c is None: return []
        lon0 = c[1]; pts = [c]
        for r in (40.0, 70.0):
            for k in range(8):
                az = math.radians(45 * k); d = math.radians(r)
                lat = math.degrees(math.asin(math.sin(d) * math.cos(az)))
                lon = lon0 + math.degrees(math.atan2(math.sin(az) * math.sin(d), math.cos(d)))
                pts.append((lat, ((lon + 180) % 360) - 180))
        return pts
    if fp["type"] == "bbox":
        la0, la1 = fp["lat"]; lo0, lo1 = fp["lon"]
        return [(la0 + (la1 - la0) * i / 2, lo0 + (lo1 - lo0) * j / 2) for i in range(3) for j in range(3)]
    if fp["type"] == "point": return [(fp["lat"], fp["lon"])]
    return []

def illum_samples(fp, now):
    return [solar_altitude(la, lo, now) for la, lo in sample_points(fp)]

def fp_illum(fp, now):
    """Illumination over the region from sampled solar altitudes: day/twilight/night if uniform, else mixed."""
    alts = illum_samples(fp, now)
    if not alts: return "unknown"
    states = {("day" if a > 6 else "twilight" if a > -6 else "night") for a in alts}
    return states.pop() if len(states) == 1 else "mixed"

def terminator_in(fp, now):
    """True only if the scene contains both sunlit (alt > 0) and dark (alt < -6) samples."""
    alts = illum_samples(fp, now)
    return bool(alts) and max(alts) > 0 and min(alts) < -6

def covers(fp, lat, lon, margin_deg=8.0):
    if fp["type"] == "disk" and fp.get("center_lon") is not None:
        return gc_deg(lat, lon, 0.0, fp["center_lon"]) <= fp["max_angle_deg"] - margin_deg
    if fp["type"] == "bbox":
        inset = 5.0 if fp.get("approx") else 0.0  # hand-estimated bounds: near-edge points fall through to the disk
        return (fp["lat"][0] + inset <= lat <= fp["lat"][1] - inset
                and fp["lon"][0] + inset <= lon <= fp["lon"][1] - inset)
    return False

# ---------- helpers ----------
def failed_recently(state, key, now, hours=24):
    cutoff = now - timedelta(hours=hours)
    return any(f["key"] == key and datetime.fromisoformat(f["at"]) > cutoff for f in state.get("fetch_failures", []))

def hours_since(state, kind, key, now, cap):
    """Hours since kind/key was last on screen, capped; never shown = cap (fully novel)."""
    ts = [datetime.fromisoformat(e["at"]) for e in state.get("displayed", []) if e["kind"] == kind and e["key"] == key]
    return cap if not ts else max(0.0, min(cap, (now - max(ts)).total_seconds() / 3600))

def region_of(cfg, fp):
    """Broad geographic bucket from the footprint center longitude (config planner.regions);
    continental bbox sectors north of 25N split into north_america / west_coast_epac by longitude."""
    c = fp_center(fp)
    if c is None: return "other"
    lat, lon = c
    if fp.get("type") == "bbox" and lat >= 25 and -130 <= lon <= -60:
        return "north_america" if lon > -115 else "west_coast_epac"
    for r in cfg["planner"].get("regions", []):
        if r["lon_min"] <= lon < r["lon_max"]: return r["name"]
    return "other"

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
    home = cfg["home"]; el, audit = [], []
    for sk, sat in cat["satellites"].items():
        for seck, sec in sat["sectors"].items():
            fp = sec["footprint"]; row = {"key": f"{sk}/{seck}", "title": f"{sat['title']} / {sec['title']}"}
            if fp["type"] not in ("disk", "bbox") or fp_center(fp) is None:
                row.update(status="ineligible", reason=("polar, no sub-satellite point" if fp["type"] == "disk" else f"footprint {fp['type']}")); audit.append(row); continue
            if not covers(fp, home["lat"], home["lon"]):
                row.update(status="ineligible", reason="does not cover home"); audit.append(row); continue
            ri = fp_illum(fp, now)
            if not product_ok(sat, seck, "geocolor", ri):
                row.update(status="ineligible", reason="geocolor unavailable on sector"); audit.append(row); continue
            detail = 2 if fp["type"] == "bbox" else 1
            novelty = 0 if recently(state, "view", row["key"], now, cfg["planner"]["family_cooldown_hours"]) else 2
            row.update(status="eligible", score=detail + novelty, reason=f"covers home; detail {detail} + novelty {novelty}; region {ri}")
            audit.append(row); el.append({"sk": sk, "seck": seck, "score": detail + novelty, "key": row["key"], "fp": fp, "row": row})
    el.sort(key=lambda c: (-c["score"], c["key"]))
    return el, audit

def lesson_candidates(cat, cfg, lessons, state, now, home_sk, home_seck):
    el, audit = [], []
    if not home_sk: return el, audit
    sat = cat["satellites"][home_sk]; fp = sat["sectors"][home_seck]["footprint"]
    region_illum = fp_illum(fp, now); term = terminator_in(fp, now)
    done = set(state.get("completed_lessons", []))
    for lid, ls in sorted(lessons.items()):
        row = {"key": lid, "title": ls["title"], "level": ls["level"]}
        if recently(state, "lesson", lid, now, cfg["planner"]["lesson_cooldown_hours"]):
            row.update(status="ineligible", reason="shown within cooldown"); audit.append(row); continue
        missing = [pr for pr in ls.get("prerequisites", []) if pr not in done]
        if missing:
            row.update(status="ineligible", reason=f"prerequisites not completed: {missing}"); audit.append(row); continue
        req = ls["constraints"].get("illumination", "any")
        if req != "any" and region_illum not in (req, "mixed"):
            row.update(status="ineligible", reason=f"needs {req}, region is {region_illum}"); audit.append(row); continue
        if "terminator" in ls.get("requires", []) and not term:
            row.update(status="ineligible", reason=f"requires terminator; sampled scene is {region_illum} with none present"); audit.append(row); continue
        bad = [o["product"] for o in ls["observations"] if not product_ok(sat, home_seck, o["product"], region_illum)]
        if bad:
            row.update(status="ineligible", reason=f"products unavailable or daytime-only in {region_illum}: {bad}"); audit.append(row); continue
        row.update(status="eligible", reason=f"prereqs met; region {region_illum}; terminator {'present' if term else 'absent'}" + (" (verified)" if "terminator" in ls.get("requires", []) else ""))
        audit.append(row); el.append(ls)
    el.sort(key=lambda l: (l["level"], l["lesson_id"]))
    return el, audit

EXPLORE_PREFS = [("water_vapor", "band_08"), ("rgb_composite", "rgb_air_mass"), ("longwave_ir", "band_13"),
                 ("rgb_composite", "awips_dust"), ("true_color_blend", "geocolor")]

EVENT_PRODUCTS = {  # product preference by event type; first one the covering sector offers wins
    "tropical_cyclone": ["geocolor", "band_13"], "severe_storm": ["geocolor", "band_13"],
    "dust": ["awips_dust", "rgb_dust", "geocolor"], "wildfire": ["rgb_fire_temperature", "fire_temperature", "band_07", "geocolor"],
    "volcano": ["rgb_ash", "ash", "rgb_so2", "band_13"], "sea_ice": ["geocolor"], "water_color": ["geocolor"],
    "flood": ["geocolor"], "snow": ["geocolor"], "temperature": ["band_13"]}

def event_candidates(cat, cfg, state, now):
    """Feed events -> (satellite, sector, product) candidates. Regional sectors beat disks; roaming mesoscale sectors are excluded."""
    el, audit = [], []
    evs = state.get("events", []) or []
    if not evs:
        audit.append({"key": "events", "status": "ineligible", "reason": "no event candidates (feed empty or missing)"}); return el, audit
    for ev in evs:
        prefs = EVENT_PRODUCTS.get(ev.get("type"), ["geocolor", "band_13"]); best = None
        for sk, sat in cat["satellites"].items():
            for seck, sec in sat["sectors"].items():
                fp = sec["footprint"]
                if fp["type"] not in ("disk", "bbox") or fp_center(fp) is None: continue
                if not covers(fp, ev["lat"], ev["lon"]): continue
                ri = fp_illum(fp, now)
                pk = next((q for q in prefs if q in sat["products"] and q in sec["available_products"]
                           and not (sat["products"][q]["daytime_only"] and ri != "day")), None)
                if not pk or failed_recently(state, f"{sk}/{seck}/{pk}", now): continue
                detail = 2 if fp["type"] == "bbox" else 1
                ctr = fp_center(fp)
                off = gc_deg(ev["lat"], ev["lon"], ctr[0], ctr[1])  # how far off-center the event sits
                if best is None or (detail, -off) > (best["detail"], -best["off"]):
                    best = {"sk": sk, "seck": seck, "pk": pk, "fp": fp, "illum": ri, "detail": detail, "off": off}
        row = {"key": f"event:{ev['id']}", "title": ev.get("headline", ev["id"]), "type": ev.get("type"), "severity": ev.get("severity", 0)}
        if not best:
            row.update(status="ineligible", reason="no covering sector offers a suitable product"); audit.append(row); continue
        recent = hours_since(state, "event", ev["id"], now, 3)
        score = round(float(ev.get("severity", 0)) + 0.5 * best["detail"] + recent / 3, 2)
        row.update(status="eligible", score=score, reason=f"{ev.get('type')} severity {ev.get('severity')}; {best['sk']}/{best['seck']}/{best['pk']} covers it ({'regional' if best['detail'] == 2 else 'disk'}); last shown {recent:.1f}h ago (cap 3h); {best['off']:.0f} deg off sector center")
        audit.append(row); el.append({**best, "event": ev, "score": score, "key": row["key"], "row": row})
    el.sort(key=lambda c: (-c["score"], c["key"]))
    return el, audit

def exploration_candidates(cat, cfg, state, now, exclude_sat):
    el, audit = [], []; cool = cfg["planner"]["family_cooldown_hours"]
    for sk, sat in cat["satellites"].items():
        for seck, sec in sat["sectors"].items():
            fp = sec["footprint"]
            if fp["type"] not in ("disk", "bbox") or fp_center(fp) is None:
                audit.append({"key": f"{sk}/{seck}", "status": "ineligible", "reason": ("polar, no sub-satellite point" if fp["type"] == "disk" else f"footprint {fp['type']}")}); continue
            if sk == exclude_sat:
                audit.append({"key": f"{sk}/{seck}", "status": "ineligible", "reason": "home satellite"}); continue
            ri = fp_illum(fp, now)
            for fam, pk in EXPLORE_PREFS:
                key = f"{sk}/{seck}/{pk}"; row = {"key": key, "title": f"{sat['title']} / {sec['title']} / {sat['products'].get(pk, {}).get('title', pk)}"}
                if pk not in sat["products"] or pk not in sec["available_products"]:
                    row.update(status="ineligible", reason="product not offered on sector"); audit.append(row); continue
                if sat["products"][pk]["daytime_only"] and ri != "day":
                    row.update(status="ineligible", reason=f"daytime-only, region is {ri}"); audit.append(row); continue
                _sk, _seck, _pk = row["key"].split("/")
                if "hourly" in cat["satellites"][_sk]["products"].get(_pk, {}).get("title", "").lower():
                    row.update(status="ineligible", reason="hourly product; 10-min 60-frame window unsupported"); audit.append(row); continue
                if failed_recently(state, row["key"], now):
                    row.update(status="ineligible", reason="fetch failed within 24h"); audit.append(row); continue
                fh = hours_since(state, "family", fam, now, cool); sh = hours_since(state, "satellite", sk, now, cool)
                reg = region_of(cfg, fp); rh = hours_since(state, "region", reg, now, cool)
                score = round(2 * fh / cool + sh / cool + (1.5 + cfg["planner"].get("region_weights", {}).get(reg, 0)) * rh / cool + (1 if ri == "day" else 0), 2)  # least recently shown wins; region weight scales recency, never overrides it
                row.update(status="eligible", score=score, reason=f"region {ri}; family last shown {fh:.1f}h ago; satellite {sh:.1f}h ago (cap {cool}h); daylight {1 if ri == 'day' else 0}; region {reg} last {rh:.1f}h ago")
                audit.append(row); el.append({"sk": sk, "seck": seck, "pk": pk, "fam": fam, "illum": ri, "region": reg, "score": score, "key": key, "fp": fp, "row": row})
    pref = {pk: i for i, (_, pk) in enumerate(EXPLORE_PREFS)}
    el.sort(key=lambda c: (-c["score"], pref[c["pk"]], c["key"]))
    return el, audit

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

    hc, a_home = home_candidates(cat, cfg, state, now)
    if hc:
        anchor = PL.get("anchor"); akey = f"{anchor['satellite']}/{anchor['sector']}" if anchor else None; c = next((x for x in hc if x["key"] == akey), hc[0]); c["row"]["status"] = "selected"; sat = cat["satellites"][c["sk"]]; unfilled.append(f"anchor: {akey} not eligible this hour; best covering view used") if (akey and c["key"] != akey) else None
        items.append({"role": "home", "_w": b["home"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], "geocolor", 60, 10),
            "reason": f"{sat['title']} / {sat['sectors'][c['seck']]['title']} covers {home['label']} ({'regional detail' if c['fp']['type']=='bbox' else 'hemispheric context'}); "
                      f"home is in {h_state} (sun {h_alt} deg); {len(hc)} covering candidates; {'anchor view, the program returns here after excursions' if c['key'] == akey else 'this one scored highest on detail+novelty'}.",
            "lesson_id": None, "focus": home_focus, "statics_policy": "focus", "group_id": None, "sync_policy": None,
            "caption": caption_from_product(cat, c["sk"], "geocolor", f"Home view over {home['label']}.")})
        home_sk, home_seck = c["sk"], c["seck"]
        items[-1]["region"] = region_of(cfg, c["fp"])
    else:
        unfilled.append("home: no sector covers home"); home_sk = home_seck = None

    lc, a_lesson = lesson_candidates(cat, cfg, lessons, state, now, home_sk, home_seck)
    if lc and len(lc[0]["observations"]) == 1 and items and items[0]["role"] == "home" \
            and lc[0]["observations"][0]["product"] == "geocolor":
        # single-observation lesson on the home product: annotate the home view instead of duplicating it
        ls = lc[0]; h = items[0]; [r.update(status="selected") for r in a_lesson if r["key"] == ls["lesson_id"]]
        h["_w"] += b["education"]; h["lesson_id"] = ls["lesson_id"]; h["group_id"] = f"lesson:{ls['lesson_id']}"
        h["reason"] += f" Carries lesson '{ls['title']}' (level {ls['level']}) as its annotation rather than a separate slot."
        h["caption"] = {"headline": ls["title"], "body": ls["narration"].get("A", ls["narration"]["intro"]),
                        "why_now": "Home view doubles as the level-1 lesson.", "claim_level": ls["claim_level"],
                        "sources": ls["sources"], "lesson_id": ls["lesson_id"]}
    elif lc:
        ls = lc[0]; gid = f"lesson:{ls['lesson_id']}"; [r.update(status="selected") for r in a_lesson if r["key"] == ls["lesson_id"]]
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

    ec, a_event = event_candidates(cat, cfg, state, now)
    if ec:
        c = ec[0]; c["row"]["status"] = "selected"; ev = c["event"]; sat = cat["satellites"][c["sk"]]
        items.append({"role": "event", "_w": b["events"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], c["pk"], 60, 10),
            "reason": f"{ev['headline']} ({ev['type']}, severity {ev['severity']}, {ev['source']}); {sat['title']} / {sat['sectors'][c['seck']]['title']} covers {ev['lat']:.1f}, {ev['lon']:.1f}; {c['pk']} chosen for this event type.",
            "lesson_id": None, "focus": {"type": "point", "lat": ev["lat"], "lon": ev["lon"], "radius_km": 800}, "statics_policy": "hold_previous",
            "group_id": None, "sync_policy": None, "event_id": ev["id"],
            "caption": {"headline": ev["headline"], "body": ev.get("description") or sat["products"][c["pk"]].get("title", c["pk"]),
                        "why_now": f"Event slot: {ev['source']} reports this as active ({ev.get('updated_at')}).",
                        "claim_level": "reported", "sources": [ev["url"]] if ev.get("url") else [], "lesson_id": None}})
        items[-1]["region"] = region_of(cfg, c["fp"])
    else:
        unfilled.append("event: no active event a satellite can show; share redistributed")

    xc, a_exp = exploration_candidates(cat, cfg, state, now, home_sk)
    if xc:
        c = xc[0]; c["row"]["status"] = "selected"; sat = cat["satellites"][c["sk"]]
        items.append({"role": "exploration", "_w": b["exploration"], "observation_spec": spec(cat, cfg, c["sk"], c["seck"], c["pk"], 60, 10),
            "reason": f"{sat['title']} / {sat['sectors'][c['seck']]['title']} in {c['illum']}; family '{c['fam']}' and this satellite not shown within cooldown; {len(xc)} candidates ranked by novelty then daylight.",
            "lesson_id": None, "focus": c["fp"], "statics_policy": "contrast", "group_id": None, "sync_policy": None,
            "caption": caption_from_product(cat, c["sk"], c["pk"], "Exploration slot: a different hemisphere, a different instrument.")})
        items[-1]["region"] = c["region"]
    else:
        unfilled.append("exploration: no eligible candidate")

    items = reconcile(items, PL["hour_minutes"], PL["min_item_minutes"])
    if PL.get("anchor") and len(items) > 1 and items[0]["role"] == "home":
        h = items[0]; first = max(PL["min_item_minutes"], h["duration_min"] // 2); back = h["duration_min"] - first
        if back >= PL["min_item_minutes"]:
            h["duration_min"] = first; h["return_minutes"] = back  # prepare expands this into a home_return segment
    local = now.astimezone()
    return {"proposal_id": local.strftime("%Y-%m-%dT%H"), "generated_at_local": local.isoformat(timespec="seconds"),
            "now_utc": now.isoformat(), "home": home, "budget": b, "items": items,
            "held_from_previous": [], "unfilled": unfilled, "status": "dry-run",
            "audit": {"home": a_home, "lesson": a_lesson, "event": a_event, "exploration": a_exp}}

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
    lines += ["", "## Audit"]
    for role, rows in prop.get("audit", {}).items():
        sel = [r for r in rows if r["status"] == "selected"]; elig = [r for r in rows if r["status"] == "eligible"]
        inel = [r for r in rows if r["status"] == "ineligible"]
        lines.append(f"### {role}: {len(sel)} selected, {len(elig)} eligible not chosen, {len(inel)} ineligible")
        for r in sel: lines.append(f"  SELECTED  {r['key']}  score={r.get('score','')}  {r['reason']}")
        for r in sorted(elig, key=lambda r: -r.get("score", 0))[:6]: lines.append(f"  eligible  {r['key']}  score={r.get('score','')}  {r['reason']}")
        reasons = {}
        for r in inel: reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        for why, n in sorted(reasons.items(), key=lambda kv: -kv[1]): lines.append(f"  ineligible x{n}: {why}")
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
    (out / "latest.json").write_text(json.dumps(prop, indent=2), encoding="utf-8")
    (out / "latest.md").write_text(render_md(prop), encoding="utf-8")
    print(render_md(prop))
    print("[STAGED] config/views_config.proposed.json written; production views_config untouched" if a.apply else "[DRY-RUN] no state written, no config touched")
    return 0

if __name__ == "__main__":
    sys.exit(main())
