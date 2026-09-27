"""A/B slot placement, the portrait canvas, and the program lock, for any render Wallpaper Engine may play."""
import json
import os
import time
from contextlib import contextmanager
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

@contextmanager
def program_lock(lock_path, owner, wait_s=0, stale_s=900):
    """Exclusive lock around program read-modify-write. Yields True if held, False if not acquired in wait_s.
    Atomic writes stop torn files; this stops lost updates between prepare (prepared) and tick (displayed)."""
    lock_path = Path(lock_path); deadline = time.time() + wait_s
    while True:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{owner} pid={os.getpid()} at={datetime.now().isoformat(timespec='seconds')}".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
            except FileNotFoundError:
                continue
            if age > stale_s:  # holder crashed; break it
                try: lock_path.unlink()
                except FileNotFoundError: pass
                continue
            if time.time() >= deadline:
                yield False
                return
            time.sleep(1)
    try:
        yield True
    finally:
        try: lock_path.unlink()
        except FileNotFoundError: pass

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
