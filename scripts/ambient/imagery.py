"""What each monitor should show, read only from what the pipeline has already published. Never fetches or renders.

satellite surface (config/surfaces.json) -> the MP4 Wallpaper Engine is playing on that surface's WE monitor
                                            (WE config.json), else wallpapers/live_focus.json, else the production
                                            pointer. The first candidate that exists on disk wins.
every other monitor                      -> the image Windows has set on it (IDesktopWallpaper::GetWallpaper) with
                                            the desktop's fit mode, which is what the statics task wrote.
Nothing usable -> the monitor keeps whatever it last showed (the viewer holds the last valid source)."""
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SURFACES = ROOT / "config" / "surfaces.json"
SURFACES_LOCAL = ROOT / "config" / "surfaces.local.json"
LIVE_FOCUS = ROOT / "wallpapers" / "live_focus.json"
PROD_POINTER = ROOT / "wallpapers" / "GOES-19_East_752W_Full_Disk_GeoColor_CIRA.prepared.txt"
VIDEO_EXT = {".mp4", ".webm", ".mkv", ".mov"}
FIT_NAMES = {0: "center", 1: "tile", 2: "stretch", 3: "fit", 4: "fill", 5: "span"}


@dataclass
class Source:
    device: str
    rect: tuple
    kind: str            # "video" | "image" | "none"
    path: str = ""
    fit: str = "fill"
    origin: str = ""     # which published output this came from
    tried: list = field(default_factory=list)

    def key(self):
        try:
            st = os.stat(self.path)
            return (self.kind, os.path.normcase(self.path), st.st_mtime_ns, st.st_size, self.fit, self.rect)
        except OSError:
            return (self.kind, os.path.normcase(self.path), None, None, self.fit, self.rect)


def _we_config_path():
    if os.environ.get("SATAMB_WE_CONFIG"):   # acceptance tests only: exercise refresh without touching WE
        return Path(os.environ["SATAMB_WE_CONFIG"])
    from config.config_loader import WALLPAPER_ENGINE_CONFIG
    return Path(WALLPAPER_ENGINE_CONFIG)


def we_files(we_monitor, cfg_path=None):
    """Files WE's config assigns to MonitorN, most specific first (one per profile block; usually exactly one)."""
    try:
        cfg = json.loads(Path(cfg_path or _we_config_path()).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    found = []

    def walk(n):
        if isinstance(n, dict):
            sw = n.get("selectedwallpapers")
            m = sw.get(f"Monitor{we_monitor}") if isinstance(sw, dict) else None
            if isinstance(m, dict) and m.get("file"):
                found.append(m["file"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(cfg)
    return found


def satellite_candidates(we_monitor, cfg_path=None):
    c = [("wallpaper_engine", f) for f in we_files(we_monitor, cfg_path)] if we_monitor is not None else []
    try:
        c.append(("live_focus", json.loads(LIVE_FOCUS.read_text(encoding="utf-8"))["mp4"]))
    except (OSError, json.JSONDecodeError, KeyError):
        pass
    try:
        c.append(("production_pointer", PROD_POINTER.read_text(encoding="utf-8").strip()))
    except OSError:
        pass
    return c


def desktop_wallpapers():
    """{(l,t,r,b): (path, fit)} for every monitor, from the shell's own wallpaper object."""
    out = {}
    try:
        from scripts.deploy.enhanced_monitor_utils import _get_dw
        dw = _get_dw()
        try:
            fit = FIT_NAMES.get(dw.GetPosition(), "fill")
        except Exception:
            fit = "fill"
        for i in range(dw.GetMonitorDevicePathCount()):
            mid = dw.GetMonitorDevicePathAt(i)
            r = dw.GetMonitorRECT(mid)
            try:
                path = dw.GetWallpaper(mid) or ""
            except Exception:
                path = ""
            out[(r.left, r.top, r.right, r.bottom)] = (path, fit)
    except Exception:
        pass
    return out


def _surfaces_path():
    """Machine-local inventory when present; see config_loader.surfaces_path."""
    try:
        from config.config_loader import surfaces_path
        return surfaces_path()
    except Exception:
        return SURFACES_LOCAL if SURFACES_LOCAL.exists() else SURFACES


def resolve(mons, surfaces_path=None, we_cfg_path=None):
    """One Source per live monitor."""
    try:
        inv = json.loads(Path(surfaces_path or _surfaces_path()).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        inv = {"surfaces": []}
    by_device = {s["device"].upper(): s for s in inv.get("surfaces", [])}
    sat_id = inv.get("satellite_surface")
    walls = None
    out = []
    for m in mons:
        s = by_device.get(m.device.upper())
        if s and s.get("id") == sat_id:
            src = Source(m.device, m.rect, "none", fit="fill")
            for origin, f in satellite_candidates(s.get("we_monitor"), we_cfg_path):
                src.tried.append(f"{origin}:{f}")
                if f and Path(f).is_file():
                    kind = "video" if Path(f).suffix.lower() in VIDEO_EXT else "image"
                    src.kind, src.path, src.origin = kind, str(Path(f)), origin
                    break
            out.append(src)
            continue
        if walls is None:
            walls = desktop_wallpapers()
        path, fit = walls.get(m.rect, ("", "fill"))
        src = Source(m.device, m.rect, "none", fit=fit, origin="desktop_wallpaper", tried=[path])
        if path and Path(path).is_file():
            src.kind = "video" if Path(path).suffix.lower() in VIDEO_EXT else "image"
            src.path = path
        out.append(src)
    return out


if __name__ == "__main__":
    from scripts.ambient import winapi as wa
    wa.set_dpi_aware()
    for s in resolve(wa.monitors()):
        print(s)
