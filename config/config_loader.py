import json
import re
from pathlib import Path

# ---------- Canonicalization (single source of truth) ----------
def canonicalize(text: str) -> str:
    """
    Normalize a string into a stable, filesystem- and key-safe form.
    - Replace micro sign(s) with ASCII 'm'
    - Replace spaces with underscores
    - Remove any char not [A-Za-z0-9_-] (note: \w is unicode-safe)
    """
    # normalize common micro variants
    text = text.replace("µ", "m").replace("μ", "m")
    # add more mappings here if needed (e.g., degree '°' → '')
    text = text.replace(" ", "_")
    return re.sub(r'[^\w\-_]', '', text)

def build_view_key(view: dict) -> str:
    """Create the canonical key 'sat_sec_im' for a view dict."""
    return canonicalize(f"{view['sat']}_{view['sec']}_{view['im']}")

# ---------- Config load ----------
_ROOT = Path(__file__).parent
REPO_ROOT = _ROOT.parent          # the checkout, wherever it lives
_ENV_PATH = _ROOT / "config_local.json"

def _resolve(v, default=None):
    """Machine paths may be absolute or repo-relative; repo-relative travels."""
    if v is None:
        return None if default is None else _resolve(default)
    p = Path(str(v).replace("\\", "/"))
    return p if p.is_absolute() else (REPO_ROOT / p)

def _we_dir():
    """Wallpaper Engine install: config value, else the usual Steam locations."""
    v = _cfg.get("wallpaper_engine_dir")
    if v:
        return Path(v)
    exe = _cfg.get("wallpaper_engine_path")
    if exe:
        return Path(exe).parent
    import os
    for base in filter(None, (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"))):
        c = Path(base) / "Steam/steamapps/common/wallpaper_engine"
        if c.exists():
            return c
    return Path("C:/Program Files (x86)/Steam/steamapps/common/wallpaper_engine")

# Load local config (user-specific) or fall back to repo-relative defaults
if _ENV_PATH.exists():
    with open(_ENV_PATH, "r", encoding="utf-8") as f:
        _cfg = json.load(f)
else:
    _cfg = {
        "output_base_dir": str(_ROOT / "output"),
        "static_dir": str(_ROOT / "static_backgrounds"),
        "logs_dir": str(_ROOT / "logs"),
        "wallpaper_engine_path": r"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\wallpaper64.exe",
        "steam_protocol": "steam://rungameid/431960",
        "deploy_script_name": "deploy-wallpaper.py",
        "homepage_url": "https://rammb2.cira.colostate.edu/"
    }

# ---------- Exports ----------
OUTPUT_BASE_DIR = _resolve(_cfg.get("output_base_dir"), "processed-images")
STATIC_DIR = _resolve(_cfg.get("static_dir"), "static_backgrounds")
LOGS_DIR = _resolve(_cfg.get("logs_dir"), "logs")
WALLPAPER_ENGINE_DIR = _we_dir()
WALLPAPER_ENGINE_EXE = str(WALLPAPER_ENGINE_DIR / "wallpaper64.exe")
WALLPAPER_ENGINE_CONFIG = WALLPAPER_ENGINE_DIR / "config.json"
PYTHON_EXE = str(REPO_ROOT / "satellite_wallpaperA/Scripts/python.exe")
STEAM_PROTOCOL = _cfg["steam_protocol"]
DEPLOY_SCRIPT_NAME = _cfg["deploy_script_name"]
HOMEPAGE_URL = _cfg["homepage_url"]

# Ensure key dirs exist (non-fatal)
for _p in (OUTPUT_BASE_DIR, STATIC_DIR, LOGS_DIR):
    try:
        Path(_p).mkdir(parents=True, exist_ok=True)
    except Exception:
        pass


# ---------- machine-local display surfaces ----------
# C3 and the Duo have different displays. The committed surfaces.json describes
# C3; a machine whose topology differs drops a surfaces.local.json beside it
# rather than editing the shared file, the same convention config_local.json
# already uses for per-machine paths. Resolved per call so a file created after
# start-up is picked up on the next cycle.
SURFACES_SHARED = _ROOT / "surfaces.json"
SURFACES_LOCAL = _ROOT / "surfaces.local.json"


def surfaces_path():
    """The surfaces inventory this machine should use."""
    return SURFACES_LOCAL if SURFACES_LOCAL.exists() else SURFACES_SHARED
