#!/usr/bin/env python3
"""Build config/rammb_catalog.json from SLIDER's own product-definition file.

Two-axis catalog: geography (satellite -> sector -> footprint) x product
(band / composite / derived, with physics family, day/night constraint, description).
Footprints: full disks from the file's sub-satellite longitude; CONUS-type sectors
from an approximate bbox table (editable); mesoscale sectors marked roaming.
"""
import html, json, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "config" / "rammb_catalog.json"
SRC = "https://slider.cira.colostate.edu/js/define-products---rammb-slider.js"
DISK_MAX_ANGLE = 75.0

# approximate fixed-sector footprints (educated guesses; refine as you learn them)
BBOX = {
    ("goes-19", "conus"): {"lat": [14, 53], "lon": [-125, -55]},
    ("goes-18", "conus"): {"lat": [14, 53], "lon": [-175, -105]},
    ("himawari", "japan"): {"lat": [22, 48], "lon": [120, 155]},
}

FAMILY_RULES = [
    (r"^band_0[1-6]", "visible_nir"),
    (r"^band_07", "shortwave_ir"),
    (r"^band_(08|09|10)", "water_vapor"),
    (r"^band_1[1-6]", "longwave_ir"),
    (r"^(geocolor|cira_geo|cira_proxy|cira_single_channel_proxyvis|shortwave_albedo)", "true_color_blend"),
    (r"(rgb|natural_color|day_snow_fog|awips_dust|fire_temperature|eumetsat_|jma_|cira_natural_fire|split_window)", "rgb_composite"),
    (r"^cloud_", "cloud_retrieval"),
    (r"glm", "lightning"),
    (r"^mrms", "radar"),
    (r"(tpw|precipitable_water|vapor_transport|cloud_free)", "moisture_retrieval"),
    (r"octane", "motion"),
    (r"(acspo_sst|gremlin|ncoda|ocean)", "level2"),
]

def family_of(key, desc):
    for pat, fam in FAMILY_RULES:
        if re.search(pat, key):
            return fam
    return "other"

def clean(s):
    s = html.unescape(s or "")
    s = re.sub(r"<a [^>]*>(.*?)</a>", r"\1", s, flags=re.S)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()

def guide_url(desc):
    m = re.search(r"href='([^']+)'", desc or "")
    if m: return m.group(1)
    m = re.search(r"(https?://\S+\.pdf)", desc or "")
    return m.group(1) if m else ""

def main():
    raw = urllib.request.urlopen(SRC, timeout=60).read().decode("utf-8", errors="replace")
    body = raw.split("=", 1)[1]
    body = re.sub(r"^\s*//.*$", "", body, flags=re.M).strip().rstrip(";")
    data = json.loads(body)

    catalog = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "source": SRC, "satellites": {}}
    for sat_key, sat in data["satellites"].items():
        title = html.unescape(sat.get("satellite_title", sat_key))
        sub_lon = None
        for sec in sat.get("sectors", {}).values():
            q = sec.get("lat_lon_query")
            if q and "lon0" in q:
                sub_lon = float(q["lon0"]); break
        if sub_lon is None:
            m = re.search(r"(\d+(?:\.\d+)?)\s*([EW])", title)
            if m:
                sub_lon = float(m.group(1)) * (-1 if m.group(2) == "W" else 1)

        products = {}
        for pk, pv in sat.get("products", {}).items():
            t = pv.get("product_title", "")
            if t.startswith("---"):
                continue
            desc_raw = pv.get("product_description", "")
            desc = clean(desc_raw)
            fam = family_of(pk, desc)
            products[pk] = {
                "title": clean(t), "family": fam, "description": desc,
                "guide_url": guide_url(desc_raw),
                "resolution": pv.get("resolution", ""),
                "daytime_only": ("daytime only" in desc.lower()) or fam == "visible_nir"
                                 or pk.startswith("day_") or pk in ("natural_color", "cira_natural_fire_color"),
            }

        sectors = {}
        for sk, sec in sat.get("sectors", {}).items():
            missing = set(sec.get("missing_products", []))
            avail = [pk for pk in products if pk not in missing]
            if "full_disk" in sk or sk in ("northern_hemisphere", "southern_hemisphere"):
                fp = {"type": "disk", "center_lat": 0.0, "center_lon": sub_lon, "max_angle_deg": DISK_MAX_ANGLE}
            elif "meso" in sk:
                fp = {"type": "roaming", "note": "NWS-directed; position follows significant weather"}
            elif (sat_key, sk) in BBOX:
                fp = {"type": "bbox", **BBOX[(sat_key, sk)], "approx": True}
            else:
                fp = {"type": "unknown", "center_lon": sub_lon}
            sectors[sk] = {
                "title": clean(sec.get("sector_title", sk)),
                "cadence_min": sec.get("defaults", {}).get("minutes_between_images"),
                "default_product": sec.get("default_product"),
                "footprint": fp,
                "available_products": avail,
            }

        catalog["satellites"][sat_key] = {"title": title, "sub_satellite_lon": sub_lon,
                                          "sectors": sectors, "products": products}

    # preserve raw source and rotate last-known-good before overwriting
    (ROOT / "config" / "rammb_catalog_source.js").write_text(raw, encoding="utf-8")
    if OUT.exists():
        OUT.replace(OUT.with_name("rammb_catalog.last_good.json"))
    OUT.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    n_sat = len(catalog["satellites"])
    n_sec = sum(len(s["sectors"]) for s in catalog["satellites"].values())
    n_prod = sum(len(s["products"]) for s in catalog["satellites"].values())
    print(f"[ OK ] {OUT.name}: {n_sat} satellites, {n_sec} sectors, {n_prod} product entries")
    for sk, s in catalog["satellites"].items():
        fams = {}
        for p in s["products"].values():
            fams[p["family"]] = fams.get(p["family"], 0) + 1
        print(f"  {sk:14} lon {s['sub_satellite_lon']!s:>7}  sectors={list(s['sectors'])}")
        print(f"  {'':14} families={fams}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
