"""Tile-path fetcher: same output contract as working_fetcher.py, no browser.

Reads the same views_config.json entries (display titles), resolves them to
catalog keys, pulls N frames at the configured step from the SLIDER tile
tree, fits each whole sector into a 1280x720 canvas (the measured size of
every frame the Playwright path ever produced), composites the Default
Borders overlay, stamps the UTC timestamp bottom-left, and writes the same
manifest.json into the same OUTPUT_BASE_DIR/<view_key>/<timestamp>/ layout.

Acquisition does not know which monitor will show the result; that stays
with the renderer.
"""
import datetime, json, pathlib, re, sys, urllib.error, urllib.request
from PIL import Image, ImageDraw, ImageFont

_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "scripts" / "slider"))
sys.path.insert(0, str(_ROOT / "scripts" / "fetch"))
from config.config_loader import OUTPUT_BASE_DIR, build_view_key
import abi_projection as ap
from frame_label import coord_lines, label_frame, load_legend, name_lines

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

H = ap.BASE
VIEWS_JSON_PATH = _ROOT / "config" / "views_config.json"
RAMMB_CATALOG = _ROOT / "config" / "rammb_catalog.json"
CANVAS = (1280, 720)
DEFAULT_BORDER = "white"
STEP_RE = re.compile(r"(\d+)")


def resolve_view(cat, view):
    """Display titles from views_config -> (sat_key, sector_key, product_key)."""
    sk = next((k for k, s in cat["satellites"].items() if s["title"] == view["sat"]), None)
    if sk is None:
        raise KeyError("satellite title not in catalog: " + view["sat"])
    sat = cat["satellites"][sk]
    seck = next((k for k, s in sat["sectors"].items() if s["title"] == view["sec"]), None)
    if seck is None:
        raise KeyError("sector title not in catalog: " + view["sec"])
    pk = next((k for k, p in sat["products"].items() if p["title"] == view["im"]), None)
    if pk is None:
        raise KeyError("product title not in catalog: " + view["im"])
    return sk, seck, pk


def latest_times(sat, sector, product):
    url = H + "/data/json/" + sat + "/" + sector + "/" + product + "/latest_times.json"
    with urllib.request.urlopen(url, timeout=30) as r:
        return [str(t) for t in json.load(r)["timestamps_int"]]


def pick_frames(times, num, step_min):
    """Oldest-first list of num timestamps spaced step_min apart, from the newest."""
    want, out, last = step_min * 60, [], None
    fmt = "%Y%m%d%H%M%S"
    for ts in times:  # newest first
        t = datetime.datetime.strptime(ts, fmt)
        if last is None or (last - t).total_seconds() >= want - 30:
            out.append(ts); last = t
        if len(out) >= num:
            break
    return list(reversed(out))


def fit_zoom(sec, product_adj, max_zoom, target):
    """Largest zoom whose full sector image fits inside the canvas; the old
    export pasted the native image 1:1 (678 px disk on a 720 px canvas)."""
    best = 0
    for z in range(0, max_zoom + 1):
        if sec["tile_size"] * (2 ** z) <= min(target):
            best = z
    return best


def fetch_png(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return Image.open(r).convert("RGBA")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        return None


def stitch_full(sat, sector, product, ts, zoom, tile, cache):
    n = 2 ** zoom
    canvas = Image.new("RGBA", (tile * n, tile * n), (0, 0, 0, 255))
    missing = 0
    for r in range(n):
        for c in range(n):
            img = fetch_png(ap.tile_url(sat, sector, product, ts, zoom, r, c))
            if img is None:
                missing += 1; continue
            canvas.paste(img, (c * tile, r * tile))
    return canvas, missing


def border_version(sat, sector, color):
    url = H + "/data/maps/" + sat + "/" + sector + "/borders/" + color + "/"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            names = re.findall(r'<a href="(\d{14})/">', r.read(40000).decode("utf-8", "replace"))
    except Exception:
        return None
    return max(names) if names else None


def stitch_borders(sat, sector, color, zoom, tile):
    ver = border_version(sat, sector, color)
    if ver is None:
        return None
    n = 2 ** zoom
    canvas = Image.new("RGBA", (tile * n, tile * n), (0, 0, 0, 0))
    for r in range(n):
        for c in range(n):
            u = (H + "/data/maps/" + sat + "/" + sector + "/borders/" + color + "/" + ver + "/"
                 + format(zoom, "02d") + "/" + format(r, "03d") + "_" + format(c, "03d") + ".png")
            img = fetch_png(u)
            if img is not None:
                canvas.paste(img, (c * tile, r * tile), img)
    return canvas


def fitted_size(img_size, canvas):
    w, h = img_size
    scale = min(canvas[0] / float(w), canvas[1] / float(h), 1.0)  # never upscale
    return max(1, int(round(w * scale))), max(1, int(round(h * scale)))


def nearest_zoom(tile, max_zoom, target):
    """Zoom whose full-sector image size is closest to target pixels."""
    return min(range(0, max_zoom + 1), key=lambda z: abs(tile * (2 ** z) - target))


def fit_to_canvas(img, canvas, overlay=None):
    """Fit the sector into the canvas; composite the border overlay at output resolution."""
    nw, nh = fitted_size(img.size, canvas)
    body = img.resize((nw, nh), Image.LANCZOS)
    if overlay is not None:
        body.alpha_composite(overlay.resize((nw, nh), Image.LANCZOS))
    out = Image.new("RGB", canvas, (0, 0, 0))
    out.paste(body.convert("RGB"), ((canvas[0] - nw) // 2, (canvas[1] - nh) // 2))
    return out


LOGOS_PNG = _ROOT / "assets" / "overlay" / "cira_noaa_logos.png"
LOGOS_JSON = _ROOT / "assets" / "overlay" / "cira_noaa_logos.json"


def load_logos():
    """CIRA/NOAA badge strip lifted from the old export, with its bottom-right anchor."""
    if not (LOGOS_PNG.exists() and LOGOS_JSON.exists()):
        return None
    meta = json.loads(LOGOS_JSON.read_text(encoding="utf-8"))
    return Image.open(LOGOS_PNG).convert("RGB"), int(meta["margin_right"]), int(meta["margin_bottom"])


def logos(img, pack):
    if pack is None:
        return img
    badge, mr, mb = pack
    img.paste(badge, (img.size[0] - mr - badge.size[0], img.size[1] - mb - badge.size[1]))
    return img


def stamp(img, ts):
    label = ts[:4] + "-" + ts[4:6] + "-" + ts[6:8] + " " + ts[8:10] + ":" + ts[10:12] + ":" + ts[12:14] + " UTC"
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 16)
    except Exception:
        font = ImageFont.load_default()
    pad, x, y = 5, 6, img.size[1] - 6
    box = d.textbbox((0, 0), label, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.rectangle((x - pad, y - th - pad, x + tw + pad, y + pad), fill=(255, 255, 255))
    d.text((x, y - th), label, fill=(0, 0, 0), font=font)
    return img


def run_view(cat, view, border=DEFAULT_BORDER):
    view_key = build_view_key(view)
    sk, seck, pk = resolve_view(cat, view)
    sl = ap.load_catalog()
    sec = sl["satellites"][sk]["sectors"][seck]
    zmax = ap.max_zoom(sl, sk, seck, pk)
    zoom = fit_zoom(sec, None, zmax, CANVAS)
    num = int(view.get("num", "60"))
    step = int(STEP_RE.search(view.get("step", "10 min")).group(1))

    print("\n" + "=" * 25 + "\n[START] " + view_key + "\n" + "=" * 25)
    print("[INFO] " + sk + "/" + seck + "/" + pk + "  zoom " + str(zoom) + " (max " + str(zmax) + ")  "
          + str(num) + " frames @ " + str(step) + " min  borders=" + str(border))

    times = pick_frames(latest_times(sk, seck, pk), num, step)
    if not times:
        print("[FAIL] no timestamps"); return
    newest = times[-1]
    stamp_dir = newest[:4] + "-" + newest[4:6] + "-" + newest[6:8] + "_" + newest[8:10] + "-" + newest[10:12] + "-" + newest[12:14]
    out_dir = pathlib.Path(OUTPUT_BASE_DIR) / view_key / stamp_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    full = sec["tile_size"] * (2 ** zoom)
    ov_zoom = nearest_zoom(sec["tile_size"], zmax, max(fitted_size((full, full), CANVAS)))
    overlay = stitch_borders(sk, seck, border, ov_zoom, sec["tile_size"]) if border else None
    if border and overlay is None:
        print("[WARN] borders/" + border + " not available for " + sk + "/" + seck + "; continuing without")

    cat_sat = cat["satellites"][sk]
    footprint = cat_sat["sectors"][seck].get("footprint")
    sub_lon = cat_sat.get("sub_satellite_lon")
    fw, fh = fitted_size((full, full), CANVAS)
    ox, oy = (CANVAS[0] - fw) // 2, (CANVAS[1] - fh) // 2
    disk_box = (ox, oy, ox + fw, oy + fh)
    coords = coord_lines(footprint, sub_lon)
    legend = load_legend()
    if not coords:
        print("[WARN] catalog states no footprint for " + sk + "/" + seck
              + "; frames go out without coordinates")

    written, cache = [], {}
    badge = load_logos()
    if badge is None:
        print("[WARN] logo asset missing; frames go out without CIRA/NOAA badges")
    for i, ts in enumerate(times):
        img, missing = stitch_full(sk, seck, pk, ts, zoom, sec["tile_size"], cache)
        frame = stamp(logos(fit_to_canvas(img, CANVAS, overlay), badge), ts)
        frame = label_frame(frame, view, footprint, sub_lon, disk_box, legend)
        name = "cira-rammb-slider---" + sk + "---" + seck + "---" + pk + "-opacity-100---" + ts + ".png"
        frame.save(out_dir / name)
        written.append(name)
        print("[INFO] " + str(i + 1).rjust(3) + "/" + str(len(times)) + "  " + ts
              + ("" if not missing else "  (" + str(missing) + " tiles missing)"))

    manifest = {
        "view_key": view_key,
        "view": {"sat": view["sat"], "sec": view["sec"], "im": view["im"],
                 "num": view.get("num", "60"), "step": view.get("step", "10 min")},
        "source": {"method": "tile", "zoom": zoom, "canvas": list(CANVAS),
                   "border": border, "parsed_timestamp": stamp_dir},
        "label": {"name": name_lines(view), "coords": coords,
                  "footprint": footprint, "disk_box": list(disk_box)},
        "frames": [{"index": i, "original": n, "standardized": "frame_" + format(i, "03d") + ".png"}
                   for i, n in enumerate(written)],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[INFO] Wrote manifest: " + str(out_dir / "manifest.json"))
    print("[END] " + view_key)


def main():
    cfg = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else VIEWS_JSON_PATH
    views = json.loads(cfg.read_text(encoding="utf-8"))
    cat = json.loads(RAMMB_CATALOG.read_text(encoding="utf-8"))
    only = sys.argv[2] if len(sys.argv) > 2 else None
    for view in views:
        if only and view.get("name") != only:
            continue
        try:
            run_view(cat, view)
        except Exception as e:
            print("[FATAL ERROR] " + view.get("name", "?") + ": " + repr(e))
    print("\n[OK] All views processed.")


if __name__ == "__main__":
    main()
