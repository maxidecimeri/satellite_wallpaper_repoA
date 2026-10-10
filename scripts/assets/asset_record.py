"""Normalized static-asset record (schema v2).

Every inferred field is a finding: value + method + confidence. Nothing is asserted
as fact unless a source actually supplied it.
"""
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 2

# What a match at each granularity actually pins down. Rough defaults, not measured.
GRANULARITY_RADIUS_KM = {"landmark": 5, "city": 25, "state": 300, "country": 1500, "unknown": None}
GRANULARITY_CONFIDENCE = {"landmark": 0.9, "city": 0.75, "state": 0.4, "country": 0.15, "unknown": 0.0}
TIME_BANDS = ("morning", "afternoon", "evening", "night")
SEASONS = ("winter", "spring", "summer", "autumn")

def finding(value=None, method="unknown", confidence=0.0):
    return {"value": value, "method": method, "confidence": round(float(confidence), 2)}

def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()

def orientation(w, h):
    if w > h: return "landscape"
    if h > w: return "portrait"
    return "square"

def blank(asset_id=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "asset_id": asset_id,
        "file": {"path": None, "bytes": None, "sha256": None, "width": None,
                 "height": None, "orientation": None},
        "source": {"provider": None, "url": None, "creator": None, "license": None,
                   "license_url": None, "original_filename": None, "imported_at": None},
        "location": {"lat": None, "lon": None, "place": None, "granularity": "unknown",
                     "radius_km": None, "method": "unknown", "confidence": 0.0},
        "capture": finding(),
        "visual": {"time_band": finding(), "season": finding(),
                   "weather": finding([]), "environment": finding([])},
    }

def validate(rec):
    """Return a list of problems; empty means valid."""
    e = []
    if rec.get("schema_version") != SCHEMA_VERSION:
        e.append("schema_version must be " + str(SCHEMA_VERSION))
    if not rec.get("asset_id"):
        e.append("asset_id missing")
    f = rec.get("file") or {}
    for k in ("path", "sha256", "width", "height", "orientation"):
        if f.get(k) in (None, ""): e.append("file." + k + " missing")
    if f.get("orientation") not in (None, "landscape", "portrait", "square"):
        e.append("file.orientation invalid")
    loc = rec.get("location") or {}
    g = loc.get("granularity")
    if g not in GRANULARITY_RADIUS_KM:
        e.append("location.granularity invalid: " + str(g))
    has_coords = loc.get("lat") is not None and loc.get("lon") is not None
    if has_coords:
        if not (-90 <= loc["lat"] <= 90): e.append("location.lat out of range")
        if not (-180 <= loc["lon"] <= 180): e.append("location.lon out of range")
        if g == "unknown": e.append("coordinates present but granularity unknown")
        if loc.get("radius_km") is None: e.append("coordinates present but radius_km missing")
    elif g != "unknown":
        e.append("granularity set without coordinates")
    for key, allowed in (("time_band", TIME_BANDS), ("season", SEASONS)):
        fd = (rec.get("visual") or {}).get(key) or {}
        if set(fd) != {"value", "method", "confidence"}:
            e.append("visual." + key + " is not a finding"); continue
        if fd["value"] is not None and fd["value"] not in allowed:
            e.append("visual." + key + " invalid value: " + str(fd["value"]))
        if not 0.0 <= fd["confidence"] <= 1.0:
            e.append("visual." + key + " confidence out of range")
    for key in ("weather", "environment"):
        fd = (rec.get("visual") or {}).get(key) or {}
        if not isinstance(fd.get("value"), list):
            e.append("visual." + key + " value must be a list")
    return e

def from_legacy(img_path, static_root, sidecar=None):
    """Build a v2 record from a legacy image plus its flat sidecar."""
    from PIL import Image
    img_path = Path(img_path)
    sidecar = sidecar if sidecar is not None else {}
    rec = blank()
    digest = sha256(img_path)
    rec["asset_id"] = "sha256:" + digest[:32]
    try:
        with Image.open(img_path) as im: w, h = im.size
    except Exception:
        w = h = None
    rec["file"].update(path=img_path.relative_to(static_root).as_posix(),
                       bytes=img_path.stat().st_size, sha256=digest,
                       width=w, height=h,
                       orientation=orientation(w, h) if w and h else None)
    rec["source"].update(provider="legacy", original_filename=img_path.name,
                         imported_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    lat, lon = sidecar.get("lat"), sidecar.get("lon")
    g = (sidecar.get("match_level") or "").strip() or "unknown"
    if g not in GRANULARITY_RADIUS_KM: g = "unknown"
    if lat is None or lon is None: g = "unknown"
    rec["location"].update(
        lat=lat, lon=lon, place=(sidecar.get("place") or None),
        granularity=g, radius_km=GRANULARITY_RADIUS_KM[g],
        method=(sidecar.get("source") or "unknown") if lat is not None else "unknown",
        confidence=GRANULARITY_CONFIDENCE[g])
    band = (sidecar.get("time_band") or "").strip()
    if band in TIME_BANDS:
        # the band is the folder it was filed under, i.e. a human sort, not a measurement
        rec["visual"]["time_band"] = finding(band, "legacy_folder", 0.6)
    return rec
