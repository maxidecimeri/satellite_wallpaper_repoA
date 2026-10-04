#!/usr/bin/env python3
"""Compile staged frame sequences to MP4. Usage: python scripts/render/make_mp4.py [view_key ...]"""
import os
import json
from datetime import datetime
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
cfg = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
seq_root = ROOT / cfg["paths"]["sequences_root"]
out_dir = ROOT / "wallpapers"
out_dir.mkdir(exist_ok=True)

CANVAS_VF = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1"  # fit whole frame on the portrait panel
SLOTTED = {"GOES-19_East_752W_Full_Disk_GeoColor_CIRA"}  # displayed view only; other views keep legacy names
STATE = out_dir / "display_state.json"

def _atomic_write(path, text):
    part = path.with_name(path.name + ".part")
    with open(part, "w", encoding="utf-8") as f:
        f.write(text); f.flush(); os.fsync(f.fileno())
    os.replace(part, path)

def _load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        print(f"[WARN] {STATE.name} unreadable; treating as empty"); return {}

def _prepare(view, tmp):
    """Place a finished render in the slot the player is not displaying; record it as prepared only."""
    st = _load_state(); vs = st.setdefault(view, {})
    avoid = vs.get("displayed") if vs.get("displayed") in ("a", "b") else vs.get("prepared")
    order = ["a", "b"] if avoid == "b" else ["b", "a"]
    err = None
    for slot in order:
        dst = (out_dir / f"{view}.{slot}.mp4").resolve()
        try:
            os.replace(tmp, dst)
        except PermissionError as e:
            err = e; continue
        vs.update(prepared=slot, prepared_path=str(dst),
                  prepared_at=datetime.now().astimezone().isoformat(timespec="seconds"))
        _atomic_write(STATE, json.dumps(st, indent=2))
        _atomic_write(out_dir / f"{view}.prepared.txt", str(dst))
        return dst
    raise err

views = sys.argv[1:] or [d.name for d in seq_root.iterdir() if d.is_dir() and (d / "staging").exists()]
for view in views:
    staging = seq_root / view / "staging"
    frames = sorted(staging.glob("frame_*.png"))
    if not frames:
        print(f"[SKIP] {view}: no staged frames"); continue
    fps = cfg.get("views", {}).get(view, {}).get("fps", cfg.get("defaults", {}).get("fps", 2.0))
    out = out_dir / f"{view}.mp4"
    tmp = out_dir / f"{view}.tmp.mp4"
    cmd = ["ffmpeg", "-y", "-framerate", str(fps), "-i", str(staging / "frame_%03d.png"),
           *(["-vf", CANVAS_VF] if view in SLOTTED else []), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(tmp)]
    print(f"[RUN ] {view}: {len(frames)} frames @ {fps} fps")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        import os, time
        for _attempt in range(5):
            try:
                if view in SLOTTED:
                    out = _prepare(view, tmp)
                else:
                    os.replace(tmp, out)
                break
            except PermissionError:
                time.sleep(2)
        else:
            print(f"[WARN] {out.name} locked by player; kept {tmp.name} for next cycle")
            continue
        print(f"[ OK ] {out.name}  ({out.stat().st_size/1024**2:.1f} MB)")
    else:
        print(f"[FAIL] {view}:"); print(r.stderr[-800:])
