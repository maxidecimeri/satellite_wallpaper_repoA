"""Labels burned into the static desktop backgrounds: place name (top-left),
coordinates with their precision (bottom-right).

Everything shown comes from the image's own asset record (schema v2) and its
original filename. Nothing is geocoded or guessed here.

The honesty that matters is precision. Most of the corpus is geocoded only to
a state or country centroid: the Kalalau Valley photograph carries Hawaii's
centroid, which falls on a different island. So a coordinate is never printed
bare. It is printed with the granularity and radius the record itself claims,
using the same radii the footprint filter already trusts, and a fix that
pins nothing down is omitted rather than dressed up.

Originals are never modified; a labelled copy is written to the cache
directory and that copy is what gets set as the wallpaper.
"""
import pathlib
import re
import sys

from PIL import Image

_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "render"))
sys.path.insert(0, str(_ROOT / "scripts"))
from annotate import chip, lat_text, load_font, lon_text, scaled_font_size, wrap_to_width  # noqa: E402

try:
    from assets.asset_record import GRANULARITY_RADIUS_KM
except Exception:                                    # standalone use
    GRANULARITY_RADIUS_KM = {"landmark": 5, "city": 25, "state": 300,
                             "country": 1500, "unknown": None}

CACHE_DIR = _ROOT / "wallpapers" / "labeled"
ORIENT_SUFFIX = re.compile(r"_(horiz|vert|horizontal|vertical)$", re.I)
# Source filenames flattened punctuation to underscores and left HTML entities
# behind, so "St__Lawrence" was "St. Lawrence" and "Grant__039_s" was "Grant's".
ENTITY_RE = re.compile(r"_+0?(39|34|38)_*", re.I)
ENTITY_CHAR = {"39": "'", "34": '"', "38": "&"}
ABBREV_RE = re.compile(r"(?<![A-Za-z0-9])(St|Mt|Ft|Dr|Pt|Ste|Mts)__")
# Trailing pixel dimensions and scale tags are filing detail, not part of the place.
DIMENSION_RE = re.compile(r"[\s_-]+\d{3,5}[\s_-]*[xX\u00d7][\s_-]*\d{3,5}[\s_-]*$")
SCALE_RE = re.compile(r"[\s_-]+(4k|8k|uhd|hd|1080p|720p|wallpaper|desktop|background)[\s_-]*$", re.I)
TITLE_WIDTH_FRACTION = 0.45

# How the fix is described. A centroid is named as one.
GRANULARITY_NOTE = {
    "landmark": "landmark",
    "city": "city",
    "state": "state centroid",
    "country": "country centroid",
}


def _cased(text):
    """Title-case only what arrived uncased; leave real names as written."""
    t = str(text).strip()
    return t.title() if t and t == t.lower() else t


def title_from_filename(path):
    """The source description, which is the most reliable name the corpus has."""
    stem = ORIENT_SUFFIX.sub("", pathlib.Path(path).stem)
    for _ in range(3):
        trimmed = SCALE_RE.sub("", DIMENSION_RE.sub("", stem))
        if trimmed == stem:
            break
        stem = trimmed
    stem = ENTITY_RE.sub(lambda m: ENTITY_CHAR[m.group(1)], stem)
    stem = ABBREV_RE.sub(lambda m: m.group(1) + ". ", stem)
    text = stem.replace("___", ", ").replace("__", ", ").replace("_", " ")
    text = re.sub(r"\s*,\s*", ", ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    if not text or re.fullmatch(r"[0-9a-f]{16,}", text, re.I):
        return ""
    return text[:1].upper() + text[1:]


def title_lines(image_path, record=None):
    name = title_from_filename(image_path)
    if name:
        return [name]
    place = ((record or {}).get("location") or {}).get("place")
    return [_cased(place)] if place else []


def coord_lines(record):
    """Coordinates plus the precision the record claims. [] when it claims none."""
    loc = (record or {}).get("location") or {}
    lat, lon = loc.get("lat"), loc.get("lon")
    if lat is None or lon is None:
        return []
    gran = loc.get("granularity") or "unknown"
    if gran not in GRANULARITY_NOTE:
        return []                                     # unknown precision states nothing
    radius = loc.get("radius_km") or GRANULARITY_RADIUS_KM.get(gran)
    note = GRANULARITY_NOTE[gran]
    if radius:
        note += " ±%g km" % float(radius)
    place = loc.get("place")
    lines = [lat_text(lat) + "  " + lon_text(lon), note]
    if place:
        lines.insert(0, _cased(place))
    return lines


def label_image(img, image_path, record):
    """Draw the title top-left and the coordinates bottom-right."""
    font = load_font(scaled_font_size(img.size[1]))
    from PIL import ImageDraw
    measure = ImageDraw.Draw(img)
    limit = int(img.size[0] * TITLE_WIDTH_FRACTION)

    wrapped = []
    for part in title_lines(image_path, record):
        wrapped.extend(wrap_to_width(measure, part, font, limit))

    chip(img, wrapped, corner="tl", style="dark", font=font)
    chip(img, coord_lines(record), corner="br", style="dark", font=font)
    return img


def labelled_copy(image_path, record, cache_dir=CACHE_DIR):
    """Write a labelled copy and return its path. The original is untouched.

    Returns the original path if there is nothing to say about the image, or
    if rendering fails, so the caller always has a wallpaper to set.
    """
    src = pathlib.Path(image_path)
    if not (title_lines(src, record) or coord_lines(record)):
        return src
    cache_dir = pathlib.Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dst = cache_dir / (ORIENT_SUFFIX.sub("", src.stem)[:120] + "__labeled" + src.suffix)
    try:
        if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
            return dst
        with Image.open(src) as im:
            out = im.convert("RGB")
            label_image(out, src, record)
            out.save(dst, quality=95)
        return dst
    except Exception as e:
        print("[WARN] could not label " + src.name + ": " + repr(e))
        return src


# ---------- legend ----------
# The labels used to be burned into the photographs, which marred them. The
# same facts now go on the satellite frame, which has black margins to spare,
# as one line per monitor. This builds the entry; frame_label draws it.

def legend_entry(image_path, record):
    """{'name': ..., 'coords': ...} for one monitor, either value possibly ''."""
    titles = title_lines(image_path, record)
    coords = coord_lines(record)
    place = coords[0] if len(coords) == 3 else ""
    fix = "  ".join(coords[-2:]) if len(coords) >= 2 else ""
    name = titles[0] if titles else place
    return {"name": name, "coords": fix}


# ---------- subject detection ----------
# Multiword only, on purpose: a bare "aurora" is also a province in the
# Philippines, and "Break of dawn, Baler, Aurora, Philippines" is a sunrise.
AURORA_RE = re.compile(r"aurora borealis|aurora australis|northern lights|"
                       r"southern lights|polar lights", re.I)


def is_aurora(image_path, record=None):
    """True when the image is an aurora photograph, by its own title."""
    if AURORA_RE.search(title_from_filename(image_path)):
        return True
    place = ((record or {}).get("location") or {}).get("place") or ""
    return bool(AURORA_RE.search(str(place)))
