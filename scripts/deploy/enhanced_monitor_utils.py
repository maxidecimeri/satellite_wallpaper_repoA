# enhanced_monitor_utils.py
"""
Enhanced monitor utilities with orientation detection and smart wallpaper assignment.
"""
import json
import os
from pathlib import Path
from typing import List, Tuple, Optional, Dict, NamedTuple
from dataclasses import dataclass

import ctypes
from ctypes import POINTER, c_ulong, c_wchar_p, c_int, wintypes

import comtypes
from comtypes import GUID, HRESULT, IUnknown, COMMETHOD
from comtypes.client import CreateObject

# ---------------- Config ----------------
RUNTIME_CONFIG = Path("runtime_config.json")

def _load_runtime_config() -> dict:
    if RUNTIME_CONFIG.exists():
        try:
            return json.loads(RUNTIME_CONFIG.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def live_monitor_index() -> Optional[int]:
    env = os.environ.get("LIVE_MONITOR_INDEX")
    if env and env.strip().isdigit():
        return int(env.strip())
    cfg = _load_runtime_config()
    if isinstance(cfg.get("live_index"), int):
        return cfg["live_index"]
    defaults = cfg.get("defaults") or {}
    if isinstance(defaults.get("live_index"), int):
        return defaults["live_index"]
    return None

# ---------------- COM definitions ----------------
CLSID_DesktopWallpaper = GUID("{C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD}")
IID_IDesktopWallpaper  = GUID("{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}")

class RECT(ctypes.Structure):
    _fields_ = [
        ("left",   ctypes.c_long),
        ("top",    ctypes.c_long),
        ("right",  ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]

DWPOS_CENTER  = 0
DWPOS_TILE    = 1
DWPOS_STRETCH = 2
DWPOS_FIT     = 3
DWPOS_FILL    = 4
DWPOS_SPAN    = 5

class IDesktopWallpaper(IUnknown):
    _iid_ = IID_IDesktopWallpaper
    _methods_ = [
        COMMETHOD([], HRESULT, 'SetWallpaper',
                  (['in'], c_wchar_p, 'monitorId'),
                  (['in'], c_wchar_p, 'wallpaper')),
        COMMETHOD([], HRESULT, 'GetWallpaper',
                  (['in'], c_wchar_p, 'monitorId'),
                  (['out', 'retval'], POINTER(c_wchar_p), 'wallpaper')),
        COMMETHOD([], HRESULT, 'GetMonitorDevicePathAt',
                  (['in'], c_ulong, 'monitorIndex'),
                  (['out', 'retval'], POINTER(c_wchar_p), 'monitorId')),
        COMMETHOD([], HRESULT, 'GetMonitorDevicePathCount',
                  (['out', 'retval'], POINTER(c_ulong), 'count')),
        COMMETHOD([], HRESULT, 'GetMonitorRECT',
                  (['in'], c_wchar_p, 'monitorId'),
                  (['out', 'retval'], POINTER(RECT), 'displayRect')),
        COMMETHOD([], HRESULT, 'SetBackgroundColor',
                  (['in'], c_ulong, 'color')),
        COMMETHOD([], HRESULT, 'GetBackgroundColor',
                  (['out', 'retval'], POINTER(c_ulong), 'color')),
        COMMETHOD([], HRESULT, 'SetPosition',
                  (['in'], c_int, 'position')),
        COMMETHOD([], HRESULT, 'GetPosition',
                  (['out', 'retval'], POINTER(c_int), 'position')),
    ]

@dataclass
class MonitorInfo:
    """Information about a monitor."""
    index: int
    monitor_id: str
    width: int
    height: int
    is_portrait: bool
    rect: RECT
    
    @property
    def orientation(self) -> str:
        return "portrait" if self.is_portrait else "landscape"

def _get_dw():
    """Return a DesktopWallpaper object using comtypes."""
    comtypes.CoInitialize()
    try:
        return CreateObject(CLSID_DesktopWallpaper, interface=IDesktopWallpaper)
    except Exception:
        comtypes.CoUninitialize()
        raise

def get_monitor_info() -> List[MonitorInfo]:
    """Get detailed information about all monitors."""
    monitors = []
    
    try:
        dw = _get_dw()
        
        # Get monitor count
        monitor_count = dw.GetMonitorDevicePathCount()
        
        live_idx = live_monitor_index()
        print(f"[DEBUG] Total monitors detected: {monitor_count}, live monitor index: {live_idx}")
        
        for i in range(monitor_count):
            # Skip if this is the live monitor
            if live_idx is not None and i == live_idx:
                print(f"[DEBUG] Skipping monitor {i} (live monitor)")
                continue
                
            try:
                # Get monitor ID and rectangle
                monitor_id = dw.GetMonitorDevicePathAt(i)
                rect = dw.GetMonitorRECT(monitor_id)
                
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                is_portrait = height > width
                
                monitors.append(MonitorInfo(
                    index=i,
                    monitor_id=monitor_id,
                    width=width,
                    height=height,
                    is_portrait=is_portrait,
                    rect=rect
                ))
                
                print(f"[DEBUG] Monitor {i}: {width}x{height} ({'portrait' if is_portrait else 'landscape'})")
                
            except Exception as e:
                print(f"[WARN] Failed to get info for monitor {i}: {e}")
                # Stop processing on first error to avoid the "24 monitors" issue
                break
                
    except Exception as e:
        print(f"[ERROR] Failed to get monitor information: {e}")
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass
    
    return monitors

def get_image_orientation(image_path: Path) -> str:
    """Determine if an image is portrait or landscape oriented."""
    try:
        # Try to get image dimensions using PIL if available
        try:
            from PIL import Image
            with Image.open(image_path) as img:
                width, height = img.size
                return "portrait" if height > width else "landscape"
        except ImportError:
            pass
        
        # Fallback: try to infer from filename
        name_lower = image_path.name.lower()
        if "_vert" in name_lower or "_portrait" in name_lower:
            return "portrait"
        elif "_horiz" in name_lower or "_landscape" in name_lower:
            return "landscape"
        
        # Default assumption
        return "landscape"
        
    except Exception as e:
        print(f"[WARN] Could not determine orientation for {image_path}: {e}")
        return "landscape"

def assign_wallpapers_by_orientation(
    monitors: List[MonitorInfo], 
    wallpaper_paths: List[Path]
) -> List[Tuple[MonitorInfo, Path]]:
    """
    Intelligently assign wallpapers to monitors based on orientation matching.
    
    Returns list of (monitor, wallpaper_path) tuples.
    """
    if not monitors or not wallpaper_paths:
        return []
    
    # Categorize wallpapers by orientation
    portrait_wallpapers = []
    landscape_wallpapers = []
    
    for wp in wallpaper_paths:
        if get_image_orientation(wp) == "portrait":
            portrait_wallpapers.append(wp)
        else:
            landscape_wallpapers.append(wp)
    
    print(f"[DEBUG] Found {len(portrait_wallpapers)} portrait and {len(landscape_wallpapers)} landscape wallpapers")
    
    # Categorize monitors by orientation
    portrait_monitors = [m for m in monitors if m.is_portrait]
    landscape_monitors = [m for m in monitors if not m.is_portrait]
    
    print(f"[DEBUG] Found {len(portrait_monitors)} portrait and {len(landscape_monitors)} landscape monitors")
    
    assignments = []
    
    # Assign portrait wallpapers to portrait monitors
    for i, monitor in enumerate(portrait_monitors):
        if portrait_wallpapers:
            wallpaper = portrait_wallpapers[i % len(portrait_wallpapers)]
        else:
            # Fallback to any available wallpaper if no portrait ones
            wallpaper = wallpaper_paths[i % len(wallpaper_paths)]
        assignments.append((monitor, wallpaper))
    
    # Assign landscape wallpapers to landscape monitors  
    for i, monitor in enumerate(landscape_monitors):
        if landscape_wallpapers:
            wallpaper = landscape_wallpapers[i % len(landscape_wallpapers)]
        else:
            # Fallback to any available wallpaper if no landscape ones
            wallpaper = wallpaper_paths[i % len(wallpaper_paths)]
        assignments.append((monitor, wallpaper))
    
    return assignments

def set_wallpapers_with_orientation_awareness(
    wallpaper_paths: List[Path], 
    scale_mode: int = DWPOS_FILL
) -> None:
    """
    Set wallpapers with automatic orientation matching.
    """
    if not wallpaper_paths:
        print("[INFO] No wallpaper paths provided; skipping wallpaper set.")
        return
    
    # Get monitor information
    monitors = get_monitor_info()
    if not monitors:
        print("[ERROR] No monitors found or all monitors are live monitors.")
        return
    
    print(f"[INFO] Found {len(monitors)} monitors (excluding live monitor):")
    for monitor in monitors:
        print(f"  Monitor {monitor.index}: {monitor.width}x{monitor.height} ({monitor.orientation})")
    
    # Assign wallpapers based on orientation
    assignments = assign_wallpapers_by_orientation(monitors, wallpaper_paths)
    
    if not assignments:
        print("[ERROR] No valid monitor-wallpaper assignments could be made.")
        return
    
    print(f"[INFO] Wallpaper assignments:")
    for monitor, wallpaper in assignments:
        wp_orientation = get_image_orientation(wallpaper)
        match_status = "OK" if wp_orientation == monitor.orientation else "WARN"
        print(f"  Monitor {monitor.index} ({monitor.orientation}): {wallpaper.name} ({wp_orientation}) [{match_status}]")
    
    # Apply wallpapers
    try:
        dw = _get_dw()
        
        # Set global position mode
        try:
            dw.SetPosition(scale_mode)
        except Exception as e:
            print(f"[WARN] SetPosition failed ({e}); continuing.")
        
        # Apply each assignment
        success_count = 0
        for monitor, wallpaper in assignments:
            try:
                wallpaper_str = str(wallpaper.resolve())
                dw.SetWallpaper(monitor.monitor_id, wallpaper_str)
                success_count += 1
                print(f"[DEBUG] Set wallpaper for monitor {monitor.index}: {wallpaper.name}")
            except Exception as e:
                print(f"[ERROR] Failed to set wallpaper for monitor {monitor.index}: {e}")
        
        print(f"[SUCCESS] Applied {success_count}/{len(assignments)} wallpapers.")
        
    except Exception as e:
        print(f"[ERROR] Failed to initialize wallpaper interface: {e}")
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass

if __name__ == "__main__":
    # Test the monitor detection
    monitors = get_monitor_info()
    print(f"\nSummary: Found {len(monitors)} monitors:")
    for monitor in monitors:
        print(f"  Monitor {monitor.index}: {monitor.width}x{monitor.height} ({monitor.orientation})")