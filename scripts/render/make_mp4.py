#!/usr/bin/env python3
"""Compile staged frame sequences to MP4. Usage: python scripts/render/make_mp4.py [view_key ...]"""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
cfg = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
seq_root = Path(cfg["paths"]["sequences_root"])
out_dir = ROOT / "wallpapers"
out_dir.mkdir(exist_ok=True)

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
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(tmp)]
    print(f"[RUN ] {view}: {len(frames)} frames @ {fps} fps")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        import os, time
        for _attempt in range(5):
            try:
                os.replace(tmp, out); break
            except PermissionError:
                time.sleep(2)
        else:
            print(f"[WARN] {out.name} locked by player; kept {tmp.name} for next cycle")
            continue
        print(f"[ OK ] {out.name}  ({out.stat().st_size/1024**2:.1f} MB)")
    else:
        print(f"[FAIL] {view}:"); print(r.stderr[-800:])
