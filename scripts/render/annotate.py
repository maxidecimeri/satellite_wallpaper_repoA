"""Shared annotation renderer: corner chips of text drawn onto a finished image.

Used by both imagery paths, so a satellite frame and a static desktop
background are labelled by the same code:

  scripts/fetch/frame_label.py    satellite frames, from the sector footprint
  scripts/assets/static_label.py  desktop backgrounds, from the asset record

This module only draws. What a label is allowed to claim is decided by the
caller from its own metadata; nothing here infers a place or a coordinate.
"""
import textwrap

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = (
    "arial.ttf",                                             # Windows
    "DejaVuSans.ttf",                                        # Linux, bare name
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",       # Linux, absolute
    "/Library/Fonts/Arial.ttf",                              # macOS
)
BASE_FONT_SIZE = 16
PAD = 5
MARGIN = 6
LINE_GAP = 2

# plate fill (RGBA), text fill
STYLES = {
    "light": ((255, 255, 255, 255), (0, 0, 0)),      # on black canvas, matches the UTC stamp
    "dark": ((0, 0, 0, 150), (238, 238, 238)),       # over photographs
}


def load_font(size=BASE_FONT_SIZE):
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def scaled_font_size(img_height, base=BASE_FONT_SIZE, reference=720):
    """Keep the label the same apparent size on a 4K photo as on a 720p frame."""
    return max(12, int(round(base * (img_height / float(reference)))))


# ---------- coordinate text ----------

def _deg(value, positive, negative):
    """2.5 -> '2.5 N'; exact zero keeps no hemisphere letter."""
    if value is None:
        return None
    v = float(value)
    hemi = "" if abs(v) < 1e-9 else (positive if v > 0 else negative)
    text = ("%.2f" % abs(v)).rstrip("0").rstrip(".") or "0"
    return text + "°" + hemi


def lat_text(v):
    return _deg(v, "N", "S")


def lon_text(v):
    return _deg(v, "E", "W")


# ---------- layout ----------

def text_width(draw, s, font):
    box = draw.textbbox((0, 0), s, font=font)
    return box[2] - box[0]


def wrap_to_width(draw, text, font, max_px):
    """Wrap on measured width rather than a character guess."""
    if not text:
        return []
    if text_width(draw, text, font) <= max_px:
        return [text]
    avg = max(1.0, text_width(draw, "abcdefghij", font) / 10.0)
    guess = max(6, int(max_px / avg))
    for n in range(guess, 5, -1):
        lines = textwrap.wrap(text, n)
        if lines and all(text_width(draw, ln, font) <= max_px for ln in lines):
            return lines
    return textwrap.wrap(text, 6) or [text]


def chip(img, lines, corner="tl", style="light", font=None, margin=MARGIN, pad=PAD, offset=0):
    """Draw one chip of text in a corner. corner: tl, tr, bl, br.

    Returns the box it occupied, or None when there was nothing to draw.
    """
    lines = [ln for ln in (lines or []) if ln]
    if not lines:
        return None
    font = font or load_font(scaled_font_size(img.size[1]))
    plate, ink = STYLES[style]
    measure = ImageDraw.Draw(img)

    widths = [text_width(measure, ln, font) for ln in lines]
    heights = [measure.textbbox((0, 0), ln, font=font)[3] -
               measure.textbbox((0, 0), ln, font=font)[1] for ln in lines]
    block_w, row = max(widths), max(heights) + LINE_GAP
    block_h = row * len(lines) - LINE_GAP

    right = corner.endswith("r")
    bottom = corner.startswith("b")
    x0 = (img.size[0] - margin - block_w) if right else margin
    y0 = (img.size[1] - margin - block_h - offset) if bottom else (margin + offset)
    box = (x0 - pad, y0 - pad, x0 + block_w + pad, y0 + block_h + pad)

    if plate[3] >= 255:
        ImageDraw.Draw(img).rectangle(box, fill=plate[:3])
        d = ImageDraw.Draw(img)
    else:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rectangle(box, fill=plate)
        img.paste(Image.alpha_composite(img.convert("RGBA"), layer).convert(img.mode))
        d = ImageDraw.Draw(img)

    y = y0
    for ln, w in zip(lines, widths):
        d.text(((x0 + block_w - w) if right else x0, y), ln, fill=ink, font=font)
        y += row
    return box
