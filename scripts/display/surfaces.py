"""Display surfaces and the scene allocator.
A scene names content roles; the allocator maps roles onto the configured surfaces (any count). Physical
identifiers (Wallpaper Engine monitor numbers) live only here and in the executor, never in planner logic.
v1 executes one layout, one_satellite. Other layouts are declared so the contract can carry them later."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SURFACES = ROOT / "config" / "surfaces.json"


def _surfaces_path():
    """Machine-local inventory when present; see config_loader.surfaces_path."""
    try:
        from config.config_loader import surfaces_path
        return surfaces_path()
    except Exception:
        local = ROOT / "config" / "surfaces.local.json"
        return local if local.exists() else SURFACES
LAYOUTS = {"one_satellite": 1, "satellite_compare": 2, "satellite_story": 3}  # satellites required; only one_satellite executes

def orientation(width, height):
    if height > width * 1.1: return "portrait"
    if width > height * 1.1: return "landscape"
    return "square"

def load_surfaces(path=None):
    inv = json.loads(Path(path or _surfaces_path()).read_text(encoding="utf-8"))
    for s in inv["surfaces"]:
        s["orientation"] = orientation(s["width"], s["height"])
    return inv

def surface(inv, sid):
    return next(s for s in inv["surfaces"] if s["id"] == sid)

def allocate(scene, inv, recent=None):
    """Return assignments [{surface, role, ...}] for the scene on this inventory.
    one_satellite: satellite -> pinned surface if configured, else a portrait surface, else the first;
    every remaining surface -> static (orientation attached so a static picker can match it)."""
    surfaces = inv.get("surfaces", [])
    if not surfaces:
        return []
    layout = scene.get("layout", "one_satellite")
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout {layout}")
    if layout != "one_satellite":
        raise NotImplementedError(f"layout {layout} is declared but not executable yet")
    pinned = inv.get("satellite_surface")
    sat = (next((s for s in surfaces if s["id"] == pinned), None)
           or next((s for s in surfaces if s["orientation"] == "portrait"), None)
           or surfaces[0])
    out = [{"surface": sat["id"], "role": "satellite", "mp4": scene.get("satellite", {}).get("mp4")}]
    for s in surfaces:
        if s["id"] != sat["id"]:
            out.append({"surface": s["id"], "role": "static", "orientation": s["orientation"]})
    return out
