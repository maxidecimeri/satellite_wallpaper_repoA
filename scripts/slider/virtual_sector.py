"""Render a virtual sector: any lat/lon centre, any canvas size.

Stitches the covering SLIDER tiles and crops to an exact canvas. This is what
makes framing independent of the fixed sectors: the planner picks a point and
a size, not a named sector.
"""
import datetime, pathlib, sys, urllib.error, urllib.request
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import abi_projection as ap

REPO = pathlib.Path(__file__).resolve().parents[2]


def fetch_tile(sat, sector, product, ts, zoom, row, col, cache):
    key = (zoom, row, col)
    if key in cache:
        return cache[key]
    url = ap.tile_url(sat, sector, product, ts, zoom, row, col)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            img = Image.open(r).convert("RGB")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        img = None
    cache[key] = img
    return img


def disk_coverage(cat, sat, sector, zoom, px, py, width, height, samples=24):
    """Fraction of the requested frame that falls on the Earth disk.

    The frame is sampled on a grid and each point tested against the disk
    ellipse built from the catalog's disk_radius_*_z0. Points outside it are
    past the limb and render black, so the planner can reframe before fetching.
    """
    sec = cat["satellites"][sat]["sectors"][sector]
    q = sec["lat_lon_query"]
    n = 2 ** zoom
    image = sec["tile_size"] * n
    rx = q["disk_radius_x_z0"] * n
    ry = q["disk_radius_y_z0"] * n
    on = 0
    for i in range(samples):
        for j in range(samples):
            x = px - width / 2.0 + (i + 0.5) * width / samples
            y = py - height / 2.0 + (j + 0.5) * height / samples
            dx = (x - image / 2.0) / rx
            dy = (image / 2.0 - y) / ry
            if dx * dx + dy * dy <= 1.0:
                on += 1
    return on / float(samples * samples)


def render(sat, sector, product, zoom, lat, lon, width, height, ts=None):
    cat = ap.load_catalog()
    loc = ap.locate(cat, sat, sector, zoom, lat, lon, product)
    tile, image = loc["tile"], loc["image"]
    coverage = disk_coverage(cat, sat, sector, zoom,
                             loc["px"], loc["py"], width, height)
    if ts is None:
        ts = str(ap.latest_time(sat, sector, product))

    left = loc["px"] - width / 2.0
    top = loc["py"] - height / 2.0
    c0, c1 = int(left // tile), int((left + width - 1) // tile)
    r0, r1 = int(top // tile), int((top + height - 1) // tile)
    ncols, nrows = c1 - c0 + 1, r1 - r0 + 1

    canvas = Image.new("RGB", (ncols * tile, nrows * tile), (0, 0, 0))
    cache, got, missing = {}, 0, 0
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            if r < 0 or c < 0 or r * tile >= image or c * tile >= image:
                missing += 1
                continue
            img = fetch_tile(sat, sector, product, ts, zoom, r, c, cache)
            if img is None:
                missing += 1
                continue
            canvas.paste(img, ((c - c0) * tile, (r - r0) * tile))
            got += 1

    ox, oy = left - c0 * tile, top - r0 * tile
    out = canvas.crop((int(round(ox)), int(round(oy)),
                       int(round(ox)) + width, int(round(oy)) + height))
    return out, ts, (ncols * nrows, got, missing), coverage


if __name__ == "__main__":
    sat, sector, product, zoom = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    lat, lon = float(sys.argv[5]), float(sys.argv[6])
    width, height = int(sys.argv[7]), int(sys.argv[8])
    img, ts, (total, got, missing), coverage = render(sat, sector, product, zoom, lat, lon, width, height)
    out = REPO / "_scratch" / datetime.date.today().isoformat() / (
        "frame_" + sat + "_" + product + "_z" + str(zoom) + "_"
        + format(lat, ".2f") + "_" + format(lon, ".2f") + "_"
        + str(width) + "x" + str(height) + ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print("time     " + ts)
    print("tiles    " + str(got) + " of " + str(total) + " fetched, " + str(missing) + " blank")
    print("canvas   " + str(width) + "x" + str(height))
    print("on disk  " + format(coverage * 100, ".1f") + "%"
          + ("" if coverage > 0.999 else "   <- runs past the limb, black fill"))
    print("saved    " + str(out))
