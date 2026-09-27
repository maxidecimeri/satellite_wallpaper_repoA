"""A/B slot placement and the portrait canvas, for any render Wallpaper Engine may play."""
import json
import os
from datetime import datetime
from pathlib import Path

CANVAS_VF = ("scale=1080:1920:force_original_aspect_ratio=decrease,"
             "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1")  # whole frame, UTC stamp included

def atomic_write(path, text):
    part = Path(path).with_name(Path(path).name + ".part")
    with open(part, "w", encoding="utf-8") as f:
        f.write(text); f.flush(); os.fsync(f.fileno())
    os.replace(part, path)

def load_state(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        print(f"[WARN] {Path(path).name} unreadable; treating as empty"); return {}

def place(view, tmp, out_dir, state_path):
    """Move a finished render into the slot the player is not displaying; record it as prepared only."""
    st = load_state(state_path); vs = st.setdefault(view, {})
    avoid = vs.get("displayed") if vs.get("displayed") in ("a", "b") else vs.get("prepared")
    order = ["a", "b"] if avoid == "b" else ["b", "a"]
    err = None
    for slot in order:
        dst = (Path(out_dir) / f"{view}.{slot}.mp4").resolve()
        try:
            os.replace(tmp, dst)
        except PermissionError as e:
            err = e; continue
        vs.update(prepared=slot, prepared_path=str(dst),
                  prepared_at=datetime.now().astimezone().isoformat(timespec="seconds"))
        atomic_write(state_path, json.dumps(st, indent=2))
        return dst
    raise err
