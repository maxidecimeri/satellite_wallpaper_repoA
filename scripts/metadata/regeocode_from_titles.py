#!/usr/bin/env python3
"""Promote coarse static-background fixes using the place names in their titles.

Most of the corpus is geocoded to a state or country centroid, which locates
nothing useful: the Kalalau Valley photograph carried Hawaii's centroid, which
is on Maui. The source filenames already name the place, so this matches a
title component against an offline gazetteer and upgrades the record.

Deliberately conservative, because a confidently wrong coordinate is worse
than an honestly coarse one. A naive pass matched "cliffs and green valley" to
a town called Green in Ohio, and a New Hampshire railway to Conway, Arkansas.
So:

  * only a whole comma-component is a candidate, never a word lifted out of a
    descriptive phrase, and never a component longer than three words;
  * where the title names a US state, the city's admin1 must agree with it;
  * a record already fixed to a landmark or city is left alone;
  * everything else keeps the coarse fix it had, which the labels state
    honestly anyway.

Dry run by default. Use --apply to write, which rewrites only the location
block and records its own method so the pass is auditable and repeatable.

    python scripts/metadata/regeocode_from_titles.py
    python scripts/metadata/regeocode_from_titles.py --apply
"""
import argparse
import collections
import json
import pathlib
import re
import sys

_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "render"))

from assets.asset_record import GRANULARITY_CONFIDENCE, GRANULARITY_RADIUS_KM, validate
from assets.static_label import title_from_filename

STATIC_ROOT = _ROOT / "static_backgrounds"
METHOD = "gazetteer:geonames-cities15000/title-component"
UPGRADABLE = {"unknown", "country", "state"}
MAX_COMPONENT_WORDS = 3

# Words that are common scenery nouns and also real town names somewhere.
STOP = {"aerial", "view", "island", "islands", "beach", "lake", "mountain", "mountains",
        "national", "park", "river", "valley", "coast", "bay", "city", "town", "village",
        "old", "new", "green", "white", "blue", "sunset", "sunrise", "winter", "summer"}

COUNTRY_ALIASES = {
    "usa": "US", "united states": "US", "uk": "GB", "england": "GB", "scotland": "GB",
    "wales": "GB", "northern ireland": "GB", "great britain": "GB", "russia": "RU",
    "south korea": "KR", "north korea": "KP", "vietnam": "VN", "laos": "LA", "syria": "SY",
    "iran": "IR", "tanzania": "TZ", "bolivia": "BO", "venezuela": "VE", "czech republic": "CZ",
    "czechia": "CZ", "uae": "AE", "united arab emirates": "AE", "ivory coast": "CI",
    "cape verde": "CV", "myanmar": "MM", "burma": "MM", "turkey": "TR", "moldova": "MD",
}


def norm(s):
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).strip()


def build_index():
    import geonamescache
    gc = geonamescache.GeonamesCache()
    countries = {c["name"].lower(): iso for iso, c in gc.get_countries().items()}
    countries.update(COUNTRY_ALIASES)
    states = {s["name"].lower(): code for code, s in gc.get_us_states().items()}
    cities = collections.defaultdict(lambda: collections.defaultdict(list))
    for c in gc.get_cities().values():
        cities[c["countrycode"]][c["name"].lower()].append(c)
    return countries, states, cities


def match(title, countries, states, cities):
    """(city, matched component) or (None, reason)."""
    parts = [p.strip() for p in title.split(",") if p.strip()]
    if len(parts) < 2:
        return None, "too few components"
    iso = countries.get(norm(parts[-1]))
    if not iso:
        return None, "country unresolved"
    admin1 = states.get(norm(parts[-2])) if iso == "US" and len(parts) >= 3 else None
    pool = cities.get(iso) or {}
    rejected_state = False
    for comp in reversed(parts[:-1]):
        key = norm(comp)
        if not key or key in STOP or len(key.split()) > MAX_COMPONENT_WORDS:
            continue
        cands = pool.get(key)
        if not cands:
            continue
        if admin1:
            in_state = [c for c in cands if c.get("admin1code") == admin1]
            if not in_state:
                rejected_state = True
                continue
            cands = in_state
        return max(cands, key=lambda c: c.get("population") or 0), comp
    return None, "wrong state" if rejected_state else "no city match"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the records")
    ap.add_argument("--root", default=str(STATIC_ROOT))
    ap.add_argument("--report", default=None, help="write a JSON report here")
    args = ap.parse_args()

    countries, states, cities = build_index()
    stats = collections.Counter()
    changes = []

    for rec_path in pathlib.Path(args.root).rglob("*.asset.json"):
        img = rec_path.with_name(rec_path.name[: -len(".asset.json")])
        if not img.exists():
            continue
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception:
            stats["unreadable record"] += 1
            continue
        loc = rec.get("location") or {}
        gran = loc.get("granularity") or "unknown"
        if gran not in UPGRADABLE:
            stats["already landmark/city"] += 1
            continue
        city, why = match(title_from_filename(img), countries, states, cities)
        if not city:
            stats[why] += 1
            continue

        before = dict(loc)
        rec["location"] = {
            "lat": float(city["latitude"]), "lon": float(city["longitude"]),
            "place": city["name"], "granularity": "city",
            "radius_km": GRANULARITY_RADIUS_KM["city"],
            "method": METHOD, "confidence": GRANULARITY_CONFIDENCE["city"],
        }
        problems = validate(rec)
        if problems:
            stats["would not validate"] += 1
            rec["location"] = before
            continue
        changes.append({"file": str(img.relative_to(args.root)), "matched": why,
                        "to": city["name"], "lat": rec["location"]["lat"],
                        "lon": rec["location"]["lon"],
                        "from_granularity": gran,
                        "from": [before.get("lat"), before.get("lon")]})
        stats["promoted to city"] += 1
        if args.apply:
            tmp = rec_path.with_suffix(".json.part")
            tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(rec_path)

    width = max((len(k) for k in stats), default=10)
    for k, v in stats.most_common():
        print("%-*s %d" % (width, k, v))
    print("\n%s: %d records" % ("WROTE" if args.apply else "DRY RUN, would write", len(changes)))
    if args.report:
        pathlib.Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(args.report).write_text(
            json.dumps({"applied": args.apply, "method": METHOD,
                        "stats": dict(stats), "changes": changes},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        print("report -> " + args.report)


if __name__ == "__main__":
    main()
