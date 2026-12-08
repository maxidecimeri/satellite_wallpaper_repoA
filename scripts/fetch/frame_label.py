"""Corner labels burned into each satellite frame: view name (top-left),
geographic coordinates (top-right).

The coordinates come from the sector footprint in rammb_catalog.json, the
same catalog entry that resolved the view and chose the tiles, so the label
cannot drift from the imagery underneath it. Nothing here is inferred: a
sector whose footprint the catalog does not pin down says so.

Drawing is shared with the static-background labels (scripts/render/annotate.py).
Chip style matches the UTC stamp tile_fetcher.stamp() already draws, and the
coordinates sit top-right because the CIRA/NOAA badges hold the bottom-right.
"""
import pathlib
import sys

from PIL import ImageDraw

_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "render"))
from annotate import MARGIN, chip, lat_text, load_font, lon_text, wrap_to_width  # noqa: E402

FONT_SIZE = 16


def coord_lines(footprint, sub_satellite_lon=None):
    """Sector footprint -> the lines for the coordinate chip.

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
        return [lat_text(lat[0]) + " to " + lat_text(lat[1]),
                lon_text(lon[0]) + " to " + lon_text(lon[1]),
                "sector bounds" + (" (approx)" if fp.get("approx") else "")]

    if kind == "roaming":
        return ["position varies", "roaming mesoscale sector"]

    if sub_satellite_lon is not None:
        return ["near " + lon_text(sub_satellite_lon), "sector bounds unlisted"]

    return []


def name_lines(view):
    """Human-readable view name: satellite and sector, then the product."""
    sat = str(view.get("sat", "")).strip()
    sec = str(view.get("sec", "")).strip()
    im = str(view.get("im", "")).strip()
    head = " · ".join(p for p in (sat, sec) if p)
    return [p for p in (head, im) if p]


def label_frame(img, view, footprint, sub_satellite_lon=None, disk_box=None):
    """Draw the name chip top-left and the coordinate chip top-right.

    disk_box is (left, top, right, bottom) of the imagery inside the canvas;
    the name is wrapped to the black margin beside it so it never covers the
    globe. Without it the half-canvas width is assumed.
    """
    font = load_font(FONT_SIZE)
    w = img.size[0]
    left_limit = (disk_box[0] if disk_box else w // 2) - MARGIN * 2
    measure = ImageDraw.Draw(img)

    wrapped = []
    for part in name_lines(view):
        wrapped.extend(wrap_to_width(measure, part, font, left_limit))

    chip(img, wrapped, corner="tl", style="light", font=font)
    chip(img, coord_lines(footprint, sub_satellite_lon), corner="tr", style="light", font=font)
    return img
