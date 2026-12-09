# scripts/wallpaper_manager.py

"""
Enhanced wallpaper manager - sets wallpapers with automatic monitor detection and orientation awareness
"""
import json
import random
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Dict

# Import enhanced monitor utilities
import sys
sys.path.append(str(Path(__file__).parent.parent))
from scripts.deploy.enhanced_monitor_utils import (
    get_monitor_info,
    filter_monitors_by_role,
    set_wallpapers_with_orientation_awareness,
    get_image_orientation,
    DWPOS_FILL
)


# Configuration
_REPO_ROOT = Path(__file__).resolve().parent.parent

def _static_root() -> Path:
    cfg_file = _REPO_ROOT / "config" / "runtime_config.json"
    try:
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        p = cfg.get("paths", {}).get("static_root")
        if p:
            return Path(p)
    except Exception as e:
        print(f"[WARN] Could not read paths.static_root ({e}); using repo-local fallback")
    return _REPO_ROOT / "static_backgrounds" / "manual_labels"

STATIC_IMAGE_ROOT = _static_root()

try:
    from assets.asset_record import effective_record, load_corrections
except Exception:
    import sys as _sys, pathlib as _pl
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
    from assets.asset_record import effective_record, load_corrections

TIME_BANDS = ["morning", "afternoon", "evening", "night"]


def get_current_time_band() -> str:
    """Determine current time of day."""
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return "morning"
    elif 12 <= hour < 17:
        return "afternoon"
    elif 17 <= hour < 21:
        return "evening"
    else:
        return "night"


def load_asset_record(image_path: Path) -> Optional[Dict]:
    """Prefer the v2 asset record; fall back to the flat legacy sidecar."""
    rec_path = image_path.with_suffix(image_path.suffix + ".asset.json")
    if rec_path.exists():
        try:
            return json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[WARN] Failed to load asset record {rec_path}: {e}")
    legacy = image_path.with_suffix(image_path.suffix + ".json")
    if legacy.exists():
        try:
            d = json.loads(legacy.read_text(encoding="utf-8"))
            return {"location": {"lat": d.get("lat"), "lon": d.get("lon"),
                                 "place": d.get("place"), "granularity": "unknown",
                                 "radius_km": None, "confidence": 0.0}}
        except Exception as e:
            print(f"[WARN] Failed to load sidecar {legacy}: {e}")
    return None


def load_geotag_sidecar(image_path: Path) -> Optional[Dict]:
    """Flat lat/lon view of the asset record, for existing callers."""
    rec = load_asset_record(image_path)
    return rec.get("location") if rec else None


def filter_by_footprint(images: List[Path], center_lat: float, center_lon: float,
                        max_angle_deg: float, min_keep: int = 8) -> List[Path]:
    """Keep images whose coordinates fall on the visible disk of the live satellite view.

    In-view = great-circle angle from the sub-satellite point <= max_angle_deg.
    Tiered fallback: if fewer than min_keep survive, use the full set.
    """
    import math
    in_view, geocoded = [], 0
    gran = {}
    for img in images:
        g = load_geotag_sidecar(img)
        if g and g.get("lat") is not None and g.get("lon") is not None:
            geocoded += 1
            k = g.get("granularity") or "unknown"
            gran[k] = gran.get(k, 0) + 1
            la1, lo1 = math.radians(g["lat"]), math.radians(g["lon"])
            la2, lo2 = math.radians(center_lat), math.radians(center_lon)
            cosang = math.sin(la1) * math.sin(la2) + math.cos(la1) * math.cos(la2) * math.cos(lo1 - lo2)
            ang = math.degrees(math.acos(min(1.0, max(-1.0, cosang))))
            # A coarse fix is a disc, not a point: let its radius reach the limb.
            slack = (g.get("radius_km") or 0) / 111.0
            if ang - slack <= max_angle_deg:
                in_view.append(img)
    if len(in_view) >= min_keep:
        print(f"[INFO] Footprint filter: {len(in_view)}/{len(images)} in view ({geocoded} geocoded; {gran})")
        return in_view
    print(f"[INFO] Footprint filter: only {len(in_view)} in view, below floor {min_keep}; using all {len(images)} ({geocoded} geocoded)")
    return images


def filter_by_geo(images: List[Path], lat_range: tuple = None, lon_range: tuple = None) -> List[Path]:
    """Filter images by geographic bounding box."""
    if not lat_range and not lon_range:
        return images  # No filtering
    
    filtered = []
    for img in images:
        geotag = load_geotag_sidecar(img)
        if geotag and geotag.get("lat") and geotag.get("lon"):
            lat, lon = geotag["lat"], geotag["lon"]
            
            # Check if within bounds
            lat_ok = True if not lat_range else (lat_range[0] <= lat <= lat_range[1])
            lon_ok = True if not lon_range else (lon_range[0] <= lon <= lon_range[1])
            
            if lat_ok and lon_ok:
                filtered.append(img)
    
    return filtered if filtered else images  # Fallback to all if no matches


def get_images_for_time(time_band: str) -> List[Path]:
    """Images whose asset record claims this time band.

    The band is a property of the image, not of the folder it sits in, so the
    whole corpus is scanned and filtered on the record. Images with no band
    recorded are not yet classified and stay out of rotation.
    """
    root = STATIC_IMAGE_ROOT.parent if STATIC_IMAGE_ROOT.name in ("morning", "afternoon", "evening", "night") else STATIC_IMAGE_ROOT
    corpus_root = root.parent if root.name == "manual_labels" else root

    _corrections = load_corrections()
    images, unclassified = [], 0
    for rec_path in corpus_root.rglob("*.asset.json"):
        img = rec_path.with_name(rec_path.name[:-len(".asset.json")])
        if not img.exists():
            continue
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rec = effective_record(rec, _corrections)
        band = ((rec.get("visual") or {}).get("time_band") or {}).get("value")
        if band == time_band:
            images.append(img)
        elif band is None:
            unclassified += 1

    if unclassified:
        print(f"[INFO] {unclassified} images have no time band recorded; not in rotation")
    print(f"[INFO] Time band '{time_band}': {len(images)} images across the corpus")
    return images


def select_wallpapers_by_orientation(
    monitors: List, 
    all_images: List[Path], 
    geo_filter: bool = False
) -> List[Path]:
    """
    Select wallpapers based on monitor orientations and available images.
    
    Args:
        monitors: List of MonitorInfo objects
        all_images: All available images for the current time band
        geo_filter: Whether to apply geographic filtering
        
    Returns:
        List of wallpaper paths, one per monitor
    """
    if not monitors or not all_images:
        return []
    
    # Filter to the live satellite view footprint
    if geo_filter:
        try:
            _cfg = json.loads((_REPO_ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
            _fp = _cfg.get("live_view_footprint", {})
        except Exception:
            _fp = {}
        all_images = filter_by_footprint(
            all_images,
            _fp.get("center_lat", 0.0), _fp.get("center_lon", -75.2),
            _fp.get("max_angle_deg", 75), _fp.get("min_keep", 8))
    
    if not all_images:
        print("[ERROR] No images available after filtering")
        return []
    
    # Categorize images by orientation
    portrait_images = [img for img in all_images if get_image_orientation(img) == "portrait"]
    landscape_images = [img for img in all_images if get_image_orientation(img) == "landscape"]
    
    print(f"[DEBUG] Available images: {len(portrait_images)} portrait, {len(landscape_images)} landscape")
    
    # Categorize monitors by orientation
    portrait_monitors = [m for m in monitors if m.is_portrait]
    landscape_monitors = [m for m in monitors if not m.is_portrait]
    
    print(f"[DEBUG] Monitor setup: {len(portrait_monitors)} portrait, {len(landscape_monitors)} landscape")
    
    selected = []
    
    # Select images for portrait monitors
    for i, monitor in enumerate(portrait_monitors):
        if portrait_images:
            # Prefer portrait images for portrait monitors
            img = random.choice(portrait_images)
        else:
            # Fallback to any available image
            img = random.choice(all_images)
        selected.append(img)
        print(f"[DEBUG] Monitor {monitor.index} (portrait): selected {img.name}")
    
    # Select images for landscape monitors
    for i, monitor in enumerate(landscape_monitors):
        if landscape_images:
            # Prefer landscape images for landscape monitors
            img = random.choice(landscape_images)
        else:
            # Fallback to any available image
            img = random.choice(all_images)
        selected.append(img)
        print(f"[DEBUG] Monitor {monitor.index} (landscape): selected {img.name}")
    
    return selected


LEGEND_PATH = _REPO_ROOT / "wallpapers" / "monitor_legend.json"
HOLD_PATH = _REPO_ROOT / "wallpapers" / "static_hold.json"
DEFAULT_HOLD_CYCLES = {"aurora_night": 3}


def _hold_cycles() -> dict:
    """config/runtime_config.json -> static_hold_cycles. Cycles, not hours."""
    try:
        cfg = json.loads((_REPO_ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
        out = dict(DEFAULT_HOLD_CYCLES)
        out.update(cfg.get("static_hold_cycles") or {})
        return out
    except Exception:
        return dict(DEFAULT_HOLD_CYCLES)


def _load_holds(band: str) -> dict:
    """Live holds for this time band. A band change drops them."""
    try:
        st = json.loads(HOLD_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if st.get("band") != band:
        return {}
    return st.get("monitors") or {}


def _save_holds(band: str, monitors: dict) -> None:
    try:
        HOLD_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = HOLD_PATH.with_suffix(".json.part")
        tmp.write_text(json.dumps({"band": band, "monitors": monitors}, indent=2), encoding="utf-8")
        tmp.replace(HOLD_PATH)
    except Exception as e:
        print(f"[WARN] Could not write hold state: {e}")


def _apply_holds(monitors, wallpapers, band):
    """Keep an aurora photograph up for several cycles instead of one.

    Statics turn over once per cycle, which is too quick for a picture worth
    looking at. An aurora shot at night is held for the configured number of
    cycles; the hold is dropped when the time band changes or the file goes
    away, so nothing can get stuck.
    """
    from assets.static_label import is_aurora
    cycles = _hold_cycles()
    held = _load_holds(band)
    out, next_holds = [], {}
    for mon, pick in zip(monitors, wallpapers):
        key = str(mon.index)
        h = held.get(key) or {}
        left = int(h.get("cycles_left") or 0)
        path = Path(h["path"]) if h.get("path") else None
        if left > 0 and path and path.exists():
            out.append(path)
            if left - 1 > 0:
                next_holds[key] = {"path": str(path), "cycles_left": left - 1}
            print(f"[INFO] Monitor {mon.index}: holding {path.name} ({left} cycle(s) left)")
            continue
        out.append(pick)
        if band == "night" and is_aurora(pick, load_asset_record(pick) or {}):
            n = max(1, int(cycles.get("aurora_night", 3))) - 1
            if n > 0:
                next_holds[key] = {"path": str(pick), "cycles_left": n}
                print(f"[INFO] Monitor {mon.index}: aurora at night, holding for {n + 1} cycles")
    _save_holds(band, next_holds)
    return out



def _annotation_enabled() -> bool:
    """config/runtime_config.json -> annotate_statics (default off).

    Burning the label into the photograph is kept for a machine that shows no
    satellite surface and so has nowhere else to put it.
    """
    try:
        cfg = json.loads((_REPO_ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
        return bool(cfg.get("annotate_statics", False))
    except Exception:
        return False


def _write_legend(monitors, wallpapers) -> None:
    """What is on each static monitor, for the satellite frame to list."""
    try:
        from assets.static_label import legend_entry
        entries = []
        for mon, wp in zip(monitors, wallpapers):
            e = legend_entry(wp, load_asset_record(wp) or {})
            e["monitor"] = mon.index
            e["file"] = Path(wp).name
            entries.append(e)
        payload = {"written_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                   "entries": entries}
        LEGEND_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LEGEND_PATH.with_suffix(".json.part")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(LEGEND_PATH)
        print(f"[INFO] Legend written for {len(entries)} monitors -> {LEGEND_PATH.name}")
    except Exception as e:
        print(f"[WARN] Could not write monitor legend: {e}")


def main():
    """Main entry point."""
    print("=" * 60)
    print("Enhanced Wallpaper Manager - Orientation-Aware Monitor Detection")
    print("=" * 60)
    
    # Get monitor information
    print("\n[1/4] Detecting monitors...")
    monitors = get_monitor_info()
    if not monitors:
        print("[FAIL] No monitors detected")
        return 1
    
    print(f"[INFO] Found {len(monitors)} monitors:")
    for monitor in monitors:
        print(f"  Monitor {monitor.index}: {monitor.width}x{monitor.height} ({monitor.orientation})")

    static_monitors = filter_monitors_by_role(monitors, "static")
    if not static_monitors:
        print("[FAIL] No monitors assigned the 'static' role")
        return 1
    print(f"[INFO] {len(static_monitors)} static monitors: {[m.index for m in static_monitors]}")
    monitors = static_monitors
    
    # Get current time band and images
    print("\n[2/4] Loading images for current time...")
    time_band = get_current_time_band()
    print(f"[INFO] Current time band: {time_band}")
    
    images = get_images_for_time(time_band)
    if not images:
        _fallbacks = {"night": ["evening", "morning", "afternoon"],
                      "evening": ["afternoon", "night", "morning"],
                      "morning": ["afternoon", "evening", "night"],
                      "afternoon": ["morning", "evening", "night"]}
        for _fb in _fallbacks.get(time_band, []):
            images = get_images_for_time(_fb)
            if images:
                print(f"[INFO] '{time_band}' band empty; falling back to '{_fb}' ({len(images)} images)")
                break
    print(f"[DEBUG] Looking in: {STATIC_IMAGE_ROOT / time_band}")
    print(f"[DEBUG] Path exists: {(STATIC_IMAGE_ROOT / time_band).exists()}")
    print(f"[DEBUG] Number of images found: {len(images)}")
    if images:
        print(f"[DEBUG] First 3 images: {[img.name for img in images[:3]]}")
        
    print(f"[INFO] Found {len(images)} images for {time_band}")
    
    if not images:
        print(f"[FAIL] No images found for {time_band}")
        return 1
    
    # Select wallpapers based on monitor orientations
    print("\n[3/4] Selecting orientation-appropriate wallpapers...")
    wallpapers = select_wallpapers_by_orientation(monitors, images, geo_filter=True)
    
    if not wallpapers:
        print("[FAIL] No wallpapers selected")
        return 1
    
    print(f"\n[INFO] Selected wallpapers:")
    for i, wp in enumerate(wallpapers):
        orientation = get_image_orientation(wp)
        print(f"  Wallpaper {i}: {wp.name} ({orientation})")
    
    # Some pictures deserve longer than one cycle.
    wallpapers = _apply_holds(monitors, wallpapers, time_band)

    # Record what is going on each monitor so the satellite frame can list it.
    # The photographs themselves are set unmarked: text on a photograph mars it,
    # and the satellite canvas has black margins that cost nothing.
    _write_legend(monitors, wallpapers)

    # Optional: burn the label into the photograph itself. Off by default.
    if _annotation_enabled():
        try:
            from assets.static_label import labelled_copy
            wallpapers = [labelled_copy(wp, load_asset_record(wp) or {}) for wp in wallpapers]
            print(f"[INFO] Annotated {len(wallpapers)} wallpapers")
        except Exception as e:
            print(f"[WARN] Annotation failed ({e}); setting unannotated originals")

    # Set wallpapers with orientation awareness
    print("\n[4/4] Setting wallpapers...")
    try:
        set_wallpapers_with_orientation_awareness(wallpapers, scale_mode=DWPOS_FILL, monitors=static_monitors)
        print("\n[SUCCESS] Wallpapers set with orientation awareness!")
        return 0
    except Exception as e:
        print(f"\n[ERROR] Failed to set wallpapers: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())