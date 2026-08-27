# set_static_wallpapers.py
# Enhanced version with dynamic monitor detection and orientation awareness
# Maintains backward compatibility with the original interface

from __future__ import annotations
import json, os
from pathlib import Path
from typing import Optional, List, Tuple

# Import the enhanced monitor utilities
import sys as _sys
from pathlib import Path as _Path
_ROOT = _Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
from scripts.deploy.enhanced_monitor_utils import (
    get_monitor_info, 
    set_wallpapers_with_orientation_awareness,
    DWPOS_FILL, DWPOS_CENTER, DWPOS_TILE, DWPOS_STRETCH, DWPOS_FIT, DWPOS_SPAN
)

# Re-export constants for backward compatibility
__all__ = [
    'set_wallpapers_for_monitors', 
    'set_wallpapers_with_orientation_awareness',
    'time_band_now',
    'DWPOS_CENTER', 'DWPOS_TILE', 'DWPOS_STRETCH', 'DWPOS_FIT', 'DWPOS_FILL', 'DWPOS_SPAN'
]

def set_wallpapers_for_monitors(paths: List[Path], scale_mode: int = DWPOS_FILL) -> None:
    """
    Legacy interface: Apply wallpapers across all monitors, skipping the 'live' monitor.
    
    This function maintains backward compatibility while using the enhanced orientation-aware
    monitor detection under the hood.
    """
    if not paths:
        print("[INFO] No image paths provided; skipping wallpaper set.")
        return

    # Use the enhanced orientation-aware function
    set_wallpapers_with_orientation_awareness(paths, scale_mode)

def time_band_now() -> str:
    """Get current time band for wallpaper selection."""
    from datetime import datetime
    h = datetime.now().hour
    if 5 <= h < 12:
        return "morning"
    if 12 <= h < 17:
        return "afternoon"
    return "evening"

if __name__ == "__main__":
    import sys
    imgs = [Path(p) for p in sys.argv[1:]]
    set_wallpapers_for_monitors(imgs)