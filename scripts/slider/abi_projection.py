"""Geostationary fixed grid projection for SLIDER tiles.

Maps lat/lon to the tile row/col SLIDER serves. Every satellite-specific
constant is read from the pinned catalog, not hardcoded here.
"""
import datetime, json, math, pathlib, sys, urllib.request

REPO = pathlib.Path(__file__).resolve().parents[2]
CATALOG = REPO / "config" / "catalog" / "define-products.js"
BASE = "https://slider.cira.colostate.edu"

# Imagery is sharded across hosts by satellite. The legacy flat
# /data/imagery/<date>/<sat>---<sector>/ tree stopped updating 2026-03-16
# and now 404s; live tiles are under the per-shard date-split path below.
# rammb-slider.* serves the same paths but 302s every tile here, so we
# request the redirect target directly.
SHARD = {"goes-18": 4, "goes-19": 5, "gk2a": 6, "himawari": 6,
         "meteosat-0deg": 6, "meteosat-12": 6, "meteosat-9": 6, "jpss": 7}

R_EQ = 6378137.0
R_POL = 6356752.31414
E2 = 1.0 - (R_POL * R_POL) / (R_EQ * R_EQ)


def load_catalog():
    raw = CATALOG.read_text(encoding="utf-8")
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])


def scan_angles(lat, lon, lon0, sat_alt_km):
    """Return (x, y) scanning angles in radians, or None if beyond the limb."""
    H = sat_alt_km * 1000.0
    phi, lam, lam0 = math.radians(lat), math.radians(lon), math.radians(lon0)
    phi_c = math.atan((R_POL ** 2 / R_EQ ** 2) * math.tan(phi))
    rc = R_POL / math.sqrt(1.0 - E2 * math.cos(phi_c) ** 2)
    sx = H - rc * math.cos(phi_c) * math.cos(lam - lam0)
    sy = -rc * math.cos(phi_c) * math.sin(lam - lam0)
    sz = rc * math.sin(phi_c)
    if H * (H - sx) < sy * sy + (R_EQ ** 2 / R_POL ** 2) * sz * sz:
        return None
    return math.asin(-sy / math.sqrt(sx * sx + sy * sy + sz * sz)), math.atan(sz / sx)


def max_zoom(cat, sat, sector, product):
    """Deepest zoom that actually tiles for this product.

    The sector max_zoom_level applies to a native 0.5 km product. Coarser
    products carry zoom_level_adjust and tile that many levels shallower.
    Verified 2026-10-17 against goes-19 full_disk: band_02 (adj 0) to z5,
    geocolor (adj 1) to z4, band_13 (adj 2) to z3.
    """
    sec = cat["satellites"][sat]["sectors"][sector]
    adj = sec.get("products", {}).get(product, {}).get("zoom_level_adjust")
    if adj is None:
        adj = cat["satellites"][sat]["products"][product].get("zoom_level_adjust", 0)
    return sec["max_zoom_level"] - adj


def locate(cat, sat, sector, zoom, lat, lon, product=None):
    sec = cat["satellites"][sat]["sectors"][sector]
    if "lat_lon_query" not in sec:
        raise SystemExit(sat + "/" + sector + " has no lat_lon_query block")
    q = sec["lat_lon_query"]
    if product is not None:
        zmax = max_zoom(cat, sat, sector, product)
        if zoom > zmax:
            raise SystemExit(product + " on " + sat + "/" + sector
                             + " tiles only to zoom " + str(zmax)
                             + "; sector max is " + str(sec["max_zoom_level"])
                             + " for a 0.5 km product")
    elif zoom > sec["max_zoom_level"]:
        raise SystemExit("zoom " + str(zoom) + " exceeds sector max " + str(sec["max_zoom_level"]))
    ang = scan_angles(lat, lon, q["lon0"], q["sat_alt"])
    if ang is None:
        raise SystemExit("point is over the limb, not visible from " + sat)
    x, y = ang
    tile, n = sec["tile_size"], 2 ** zoom
    image = tile * n
    px = image / 2.0 + (x / q["max_rad_x"]) * q["disk_radius_x_z0"] * n
    py = image / 2.0 - (y / q["max_rad_y"]) * q["disk_radius_y_z0"] * n
    return {"row": int(py // tile), "col": int(px // tile),
            "px": px, "py": py, "image": image, "tile": tile,
            "in_tile_x": px % tile, "in_tile_y": py % tile}


def latest_time(sat, sector, product):
    url = BASE + "/data/json/" + sat + "/" + sector + "/" + product + "/latest_times.json"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)["timestamps_int"][0]


def tile_url(sat, sector, product, ts, zoom, row, col):
    ts = str(ts)
    if sat not in SHARD:
        raise SystemExit("no imagery shard known for " + sat)
    return (BASE + "/data/rammb-slider" + str(SHARD[sat]) + "/slider/data_location_01/"
            + ts[:4] + "/" + ts[4:6] + "/" + ts[6:8] + "/" + sat + "/" + sector + "/"
            + product + "/" + ts + "/" + format(zoom, "02d") + "/"
            + format(row, "03d") + "_" + format(col, "03d") + ".png")


if __name__ == "__main__":
    sat, sector, product, zoom, lat, lon = (
        sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]),
        float(sys.argv[5]), float(sys.argv[6]))
    loc = locate(load_catalog(), sat, sector, zoom, lat, lon, product)
    ts = latest_time(sat, sector, product)
    url = tile_url(sat, sector, product, ts, zoom, loc["row"], loc["col"])
    print("image   " + str(loc["image"]) + "px, tile " + str(loc["tile"]) + "px")
    print("pixel   " + format(loc["px"], ".1f") + ", " + format(loc["py"], ".1f"))
    print("tile    row " + str(loc["row"]) + " col " + str(loc["col"])
          + "  (offset " + format(loc["in_tile_x"], ".0f") + ", "
          + format(loc["in_tile_y"], ".0f") + ")")
    print("time    " + str(ts))
    print(url)
    out = REPO / "_scratch" / datetime.date.today().isoformat() / ("probe_" + sat + "_z" + str(zoom)
          + "_" + str(loc["row"]) + "_" + str(loc["col"]) + ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(url, out)
    print("saved   " + str(out))
