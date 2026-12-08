"""Corner labels burned into each frame: view name (top-left), geographic
coordinates (top-right).

The coordinates come from the sector footprint in rammb_catalog.json, the
same catalog entry that resolved the view and chose the tiles, so the label
cannot drift from the imagery underneath it. Nothing here is inferred: a
sector whose footprint the catalog does not pin down says so.

Chip style (white box, black Arial 16) is the one tile_fetcher.stamp()
already uses for the UTC timestamp, so the three corners match.
"""
import textwrap

from PIL import ImageDraw, ImageFont

FONT_SIZE = 16
FONT_CANDIDATES = (
    "arial.ttf",                                             # Windows
    "DejaVuSans.ttf",                                        # Linux, bare name
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",       # Linux, absolute
    "/Library/Fonts/Arial.ttf",                              # macOS
)
PAD = 5
MARGIN = 6
LINE_GAP = 2


def load_font(size=FONT_SIZE):
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


# ---------- coordinate formatting ----------

def _deg(value, positive, negative):
    """2.5 -> '2.5 N'; exact zero keeps no hemisphere letter."""
    if value is None:
        return None
    v = float(value)
    hemi = "" if abs(v) < 1e-9 else (positive if v > 0 else negative)
    mag = abs(v)
    text = ("%.2f" % mag).rstrip("0").rstrip(".")
    if text == "":
        text = "0"
    return text + "°" + hemi


def lat_text(v):
    return _deg(v, "N", "S")


def lon_text(v):
    return _deg(v, "E", "W")


def coord_lines(footprint, sub_satellite_lon=None):
    """Sector footprint -> the lines for the top-right chip.

    Returns [] when the catalog does not state a position; the caller draws
    nothing rather than guessing one.
    """
    fp = footprint or {}
    kind = fp.get("type")

    if kind == "disk":
        lat, lon = fp.get("center_lat"), fp.get("center_lon")
        if lon is None:
            return []
        lines = [(lat_text(lat) or "0°") + "  " + lon_text(lon), "sub-satellite point"]
        ang = fp.get("max_angle_deg")
        if ang:
            lines[1] += " ±" + ("%g" % float(ang)) + "°"
        return lines

    if kind == "bbox":
        lat, lon = fp.get("lat"), fp.get("lon")
        if not (lat and lon):
            return []
        lines = [
            lat_text(lat[0]) + " to " + lat_text(lat[1]),
            lon_text(lon[0]) + " to " + lon_text(lon[1]),
            "sector bounds" + (" (approx)" if fp.get("approx") else ""),
        ]
        return lines

    if kind == "roaming":
        return ["position varies", "roaming mesoscale sector"]

    if sub_satellite_lon is not None:
        return ["near " + lon_text(sub_satellite_lon), "sector bounds unlisted"]

    return []


# ---------- name formatting ----------

def name_lines(view, max_chars=34):
    """Human-readable view name: satellite, sector, then product."""
    sat = str(view.get("sat", "")).strip()
    sec = str(view.get("sec", "")).strip()
    im = str(view.get("im", "")).strip()
    head = " · ".join(p for p in (sat, sec) if p)
    out = []
    for part in (head, im):
        if part:
            out.extend(textwrap.wrap(part, max_chars) or [part])
    return out


# ---------- drawing ----------

def _chip(draw, lines, font, anchor_x, top, align_right=False):
    if not lines:
        return
    widths, heights = [], []
    for ln in lines:
        box = draw.textbbox((0, 0), ln, font=font)
        widths.append(box[2] - box[0])
        heights.append(box[3] - box[1])
    block_w = max(widths)
    row = max(heights) + LINE_GAP
    block_h = row * len(lines) - LINE_GAP
    x0 = (anchor_x - block_w) if align_right else anchor_x
    draw.rectangle(
        (x0 - PAD, top - PAD, x0 + block_w + PAD, top + block_h + PAD),
        fill=(255, 255, 255),
    )
    y = top
    for ln, w in zip(lines, widths):
        draw.text(((x0 + block_w - w) if align_right else x0, y), ln,
                  fill=(0, 0, 0), font=font)
        y += row


def label_frame(img, view, footprint, sub_satellite_lon=None, disk_box=None):
    """Draw the name chip top-left and the coordinate chip top-right.

    disk_box is (left, top, right, bottom) of the imagery inside the canvas;
    the chips are wrapped to the black margin beside it so neither covers
    the globe. Without it the full canvas width is assumed.
    """
    d = ImageDraw.Draw(img)
    font = load_font()
    w = img.size[0]
    left_limit = (disk_box[0] if disk_box else w // 2) - MARGIN * 2
    right_limit = w - (disk_box[2] if disk_box else w // 2) - MARGIN * 2

    approx_char = max(6, FONT_SIZE // 2)
    _chip(d, name_lines(view, max(8, int(left_limit / approx_char))), font,
          MARGIN, MARGIN)
    _chip(d, coord_lines(footprint, sub_satellite_lon), font,
          w - MARGIN, MARGIN, align_right=True)
    return img
