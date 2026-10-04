#!/usr/bin/env python3
"""Read back what Wallpaper Engine is actually playing; the only writer of `displayed` state."""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "wallpapers"
STATE = OUT / "display_state.json"
sys.path.insert(0, str(ROOT))
from config.config_loader import WALLPAPER_ENGINE_CONFIG as WE_CONFIG
VIEW = "GOES-19_East_752W_Full_Disk_GeoColor_CIRA"
MONITOR = "Monitor2"
TIMEOUT = 30

def norm(p):
    return os.path.normcase(os.path.normpath(str(p)))

def atomic_write(path, text):
    part = path.with_name(path.name + ".part")
    with open(part, "w", encoding="utf-8") as f:
        f.write(text); f.flush(); os.fsync(f.fileno())
    os.replace(part, path)

def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        print(f"[WARN] {STATE.name} unreadable; treating as empty"); return {}

def observed(cfg):
    found = []
    def walk(n):
        if isinstance(n, dict):
            sw = n.get("selectedwallpapers")
            if isinstance(sw, dict) and isinstance(sw.get(MONITOR), dict) and "file" in sw[MONITOR]:
                found.append(sw[MONITOR]["file"])
            for v in n.values(): walk(v)
        elif isinstance(n, list):
            for v in n: walk(v)
    walk(cfg)
    return found

def slot_of(path):
    n = norm(path)
    for s in ("a", "b"):
        if n == norm(OUT / f"{VIEW}.{s}.mp4"): return s
    return "legacy" if n == norm(OUT / f"{VIEW}.mp4") else "other"

def main():
    st = load_state(); vs = st.setdefault(VIEW, {})
    target = vs.get("prepared_path")
    if not target:
        print("[SKIP] nothing prepared"); return 0
    deadline = time.time() + TIMEOUT; seen = []
    while True:
        try:
            seen = observed(json.loads(WE_CONFIG.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            seen = []
        hit = any(norm(f) == norm(target) for f in seen)
        if hit or time.time() >= deadline: break
        time.sleep(2)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    vs["observed"] = seen; vs["checked_at"] = now
    if hit:
        vs.update(displayed=vs.get("prepared"), displayed_path=target, displayed_at=now, confirmation="confirmed")
        print(f"[ OK ] displayed confirmed: {Path(target).name}  (blocks seen: {len(seen)})")
    else:
        cur = seen[0] if seen else None
        vs.update(displayed=slot_of(cur) if cur else None, displayed_path=cur, confirmation="unconfirmed")
        print(f"[WARN] WE not showing {Path(target).name} after {TIMEOUT}s; observed {seen}")
    atomic_write(STATE, json.dumps(st, indent=2))
    return 0 if hit else 1

if __name__ == "__main__":
    sys.exit(main())
