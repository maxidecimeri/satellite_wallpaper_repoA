#!/usr/bin/env python3
"""Live acceptance run against the running host. Drives synthetic input with SendInput (test-only; the product
itself never injects or captures input), measures, screenshots, and writes evidence to docs/ambient/evidence/.

  python scripts/ambient/tests/acceptance.py manual          hotkey / jitter / pointer / keyboard / toggle / ctl
  python scripts/ambient/tests/acceptance.py auto <idle_s>   wait for automatic activation at a short threshold
  python scripts/ambient/tests/acceptance.py suppress <idle_s>  hold a display power request; must NOT activate

Keys sent: Ctrl+Alt+Shift+F12 (consumed by the hotkey) and a lone Shift (harmless in any application)."""
import ctypes
import ctypes.wintypes as w
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ambient import winapi as wa
from scripts.ambient import win32ui as ui
from scripts.ambient import settings as st

EVID = ROOT / "docs" / "ambient" / "evidence"
user32 = ui.user32
results = []


# ---------- synthetic input ----------
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


def send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def key(vk, up=False):
    i = INPUT(1)
    i.u.ki = KEYBDINPUT(vk, 0, 2 if up else 0, 0, 0)
    return i


def move(dx, dy):
    i = INPUT(0)
    i.u.mi = MOUSEINPUT(dx, dy, 0, 0x1, 0, 0)  # MOUSEEVENTF_MOVE, relative
    return i


def hotkey():
    mods = [0x11, 0x12, 0x10]  # ctrl alt shift
    send(*[key(m) for m in mods], key(0x7B), key(0x7B, True), *[key(m, True) for m in reversed(mods)])


# ---------- observation ----------
def viewer_visible():
    found = []

    def cb(h, lp):
        if wa.window_class(h) == ui.VIEW_CLASS and user32.IsWindowVisible(h):
            found.append(h)
        return True

    user32.EnumWindows(wa.EnumWindowsProc(cb), 0)
    return found


def wait_for(pred, timeout, step=0.005):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if pred():
            return time.perf_counter() - t0
        time.sleep(step)
    return None


def windows_snapshot():
    """Visible top-level windows in z-order with placement and minimised/maximised state, plus focus."""
    out = []

    def cb(h, lp):
        if user32.IsWindowVisible(h) and wa.window_class(h) != ui.VIEW_CLASS:
            out.append((h, wa.window_class(h), wa.window_rect(h), bool(user32.IsIconic(h)), bool(user32.IsZoomed(h)),
                        wa.cloaked(h)))
        return True

    user32.EnumWindows(wa.EnumWindowsProc(cb), 0)
    return {"foreground": wa.foreground_window(), "windows": out, "monitors": wa.topology_signature()}


def shot(name):
    from PIL import ImageGrab
    EVID.mkdir(parents=True, exist_ok=True)
    im = ImageGrab.grab(all_screens=True)
    p = EVID / f"{name}.jpg"
    im.convert("RGB").save(p, quality=88)
    im.resize((im.width // 4, im.height // 4)).save(EVID / f"{name}_quarter.png")
    return str(p.relative_to(ROOT))


def record(name, ok, **detail):
    results.append({"test": name, "pass": bool(ok), **detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {json.dumps(detail, default=str)}", flush=True)


def ctl(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts/ambient/ambient_ctl.py"), *args], capture_output=True,
                          text=True).stdout


def status():
    ui.send_command("status")
    return json.loads((ROOT / "logs/ambient_status.json").read_text(encoding="utf-8"))


def settle():
    time.sleep(1.0)


# ---------- suites ----------
def manual():
    cursor0 = wa.cursor_pos()
    before = windows_snapshot()

    hotkey()
    t = wait_for(lambda: viewer_visible(), 10)
    vis = viewer_visible()
    record("hotkey opens viewer on every monitor", t is not None and len(vis) == len(wa.monitors()),
           seconds_to_visible=round(t or -1, 3), surfaces=len(vis), monitors=len(wa.monitors()))
    record("focus unchanged while viewing", wa.foreground_window() == before["foreground"])
    time.sleep(2.5)  # let a couple of video frames arrive
    record("screenshot: manual view", True, file=shot("manual_view"))

    for dx, dy in [(2, 0), (-2, 1), (0, -1), (1, 1), (-1, -1), (1, 0), (-1, 0)] * 3:   # ~1 s of hand tremor
        send(move(dx, dy)); time.sleep(0.05)
    time.sleep(0.6)
    record("mouse jitter (<= 2 px) does not dismiss", bool(viewer_visible()))

    t0 = time.perf_counter()
    send(move(40, 0))
    t = wait_for(lambda: not viewer_visible(), 3)
    record("pointer movement dismisses", t is not None, latency_ms=round((t or 0) * 1000, 1))
    send(move(-40, 0))
    settle()

    hotkey()
    wait_for(lambda: viewer_visible(), 10)
    time.sleep(1.5)
    send(key(0x10)); t = wait_for(lambda: not viewer_visible(), 3); send(key(0x10, True))
    record("keyboard dismisses", t is not None, latency_ms=round((t or 0) * 1000, 1))
    settle()

    hotkey()
    wait_for(lambda: viewer_visible(), 10)
    time.sleep(1.5)
    hotkey()
    t = wait_for(lambda: not viewer_visible(), 3)
    time.sleep(2.5)
    record("hotkey again exits and does not reopen", t is not None and not viewer_visible(),
           latency_ms=round((t or 0) * 1000, 1))

    ctl("show"); t = wait_for(lambda: viewer_visible(), 10)
    record("ambient_ctl show", t is not None, seconds_to_visible=round(t or -1, 3))
    time.sleep(1.0)
    ctl("stop"); t = wait_for(lambda: not viewer_visible(), 5)
    record("ambient_ctl stop terminates viewing", t is not None and not status()["viewer"]["running"])

    user32.SetCursorPos(*cursor0)
    after = windows_snapshot()
    same_fg = after["foreground"] == before["foreground"]
    bw = {h: x for h, *x in [(e[0], e[1:]) for e in before["windows"]]}
    aw = {h: x for h, *x in [(e[0], e[1:]) for e in after["windows"]]}
    changed = [(h, bw[h], aw[h]) for h in bw if h in aw and bw[h] != aw[h]]
    order_b = [e[0] for e in before["windows"] if e[0] in aw]
    order_a = [e[0] for e in after["windows"] if e[0] in bw]
    record("workspace preserved: focus, placement, min/max state, z-order, monitors",
           same_fg and not changed and order_a == order_b and after["monitors"] == before["monitors"],
           windows=len(bw), changed=changed, z_order_same=order_a == order_b, foreground_same=same_fg)


def auto(idle_s):
    ctl("idle", str(idle_s)); ctl("auto", "on")
    send(move(1, 0)); send(move(-1, 0))   # last input = now, so the interval below is the real idle wait
    before = windows_snapshot()
    t0 = time.perf_counter()
    t = wait_for(lambda: viewer_visible(), idle_s + 30, step=0.1)
    idle_at_show = wa.idle_seconds()
    record(f"automatic activation after {idle_s}s idle", t is not None, seconds_after_last_input=round(t or -1, 1),
           idle_at_show=round(idle_at_show, 1), focus_unchanged=wa.foreground_window() == before["foreground"])
    if t is None:
        return
    time.sleep(3)
    record("screenshot: automatic view", True, file=shot("auto_view"))
    send(move(30, 30)); tt = wait_for(lambda: not viewer_visible(), 3); send(move(-30, -30))
    record("resumed activity dismisses automatic view", tt is not None, latency_ms=round((tt or 0) * 1000, 1))
    time.sleep(min(idle_s * 0.6, 20))
    record("no immediate re-activation after dismissal", not viewer_visible())


def suppress(idle_s):
    ctl("idle", str(idle_s)); ctl("auto", "on")
    k32 = ctypes.WinDLL("kernel32")
    k32.SetThreadExecutionState(0x80000000 | 0x2)  # what a video player or meeting app does
    try:
        appeared = wait_for(lambda: viewer_visible(), idle_s + 15, step=0.2)
        s = status()
        record("display power request (video/call/presentation) suppresses activation", appeared is None,
               blockers=s.get("blockers"), idle=s.get("idle_s"))
    finally:
        k32.SetThreadExecutionState(0x80000000)
    appeared = wait_for(lambda: viewer_visible(), 15, step=0.2)
    record("activation proceeds once the request is released", appeared is not None)
    if appeared:
        send(move(30, 0)); wait_for(lambda: not viewer_visible(), 3); send(move(-30, 0))


def descendants(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | ForEach-Object { '{0} {1} {2}' -f $_.ProcessId, $_.ParentProcessId, $_.Name }"],
                         capture_output=True, text=True).stdout
    rows = [l.split(None, 2) for l in out.splitlines() if l.strip()]
    kids = {}
    for c, par, n in rows:
        kids.setdefault(int(par), []).append((int(c), n))
    found, todo = [], [pid]
    while todo:
        for c, n in kids.get(todo.pop(), []):
            found.append((c, n)); todo.append(c)
    return found


def failure():
    k32 = ctypes.WinDLL("kernel32"); nt = ctypes.WinDLL("ntdll")
    k32.OpenProcess.restype = w.HANDLE
    host = status()["pid"]
    ctl("auto", "off")   # keep the automatic path out of these manual-launch experiments

    # 1. Viewer hangs: suspend every thread of the real viewer interpreter from outside.
    ctl("show"); wait_for(lambda: viewer_visible(), 10); time.sleep(1)
    tree = descendants(host)
    real = [c for c, n in tree if n.lower() == "python.exe"][-1]
    h = k32.OpenProcess(0x0800, False, real)  # PROCESS_SUSPEND_RESUME
    nt.NtSuspendProcess(h)
    t = wait_for(lambda: not viewer_visible(), 30, step=0.2)
    left = [x for x in descendants(host)]
    record("hung viewer is killed by the host watchdog (no frozen surface left)", t is not None and not left,
           seconds=round(t or -1, 1), leftover=left)
    k32.CloseHandle(h)
    time.sleep(3)
    record("hang counted as a viewing-layer failure (auto backs off)", status()["viewer"]["failures"] >= 1,
           viewer=status()["viewer"])
    ctl("auto", "off")   # reload clears the backoff

    # 2. Viewer crashes: terminate the real interpreter abruptly.
    ctl("show"); wait_for(lambda: viewer_visible(), 10); time.sleep(1)
    tree = descendants(host)
    real = [c for c, n in tree if n.lower() == "python.exe"][-1]
    subprocess.run(["taskkill", "/F", "/PID", str(real)], capture_output=True)
    t = wait_for(lambda: not viewer_visible(), 10, step=0.05)
    time.sleep(2)
    left = [x for x in descendants(host) if "ffmpeg" in x[1].lower()]
    record("crashed viewer leaves no surface and no orphaned decoder", t is not None and not left,
           seconds=round(t or -1, 2), leftover=left)

    # 3. Host dies abruptly while viewing: job close must take the viewer and decoders with it.
    ctl("auto", "off")
    ctl("show"); wait_for(lambda: viewer_visible(), 10); time.sleep(1)
    before = descendants(host)
    subprocess.run(["taskkill", "/F", "/PID", str(host)], capture_output=True)
    t = wait_for(lambda: not viewer_visible(), 10, step=0.05)
    time.sleep(2)
    alive = [(c, n) for c, n in before if k32.OpenProcess(0x1000, False, c) and
             subprocess.run(["tasklist", "/FI", f"PID eq {c}", "/NH"], capture_output=True, text=True).stdout.count(str(c))]
    record("host killed while viewing: surface gone, viewer and decoders gone", t is not None and not alive,
           seconds=round(t or -1, 2), tree_before=before, still_alive=alive)
    ctl("start"); time.sleep(3)
    record("host restarts cleanly after abnormal termination", bool(user32.FindWindowW(ui.HOST_CLASS, None)))


def refresh():
    """Imagery refresh while showing, and retention of the last valid imagery. Uses a temporary WE config (env
    override) so the real Wallpaper Engine config is never touched."""
    import os, tempfile
    import numpy as np
    from PIL import ImageGrab
    from scripts.ambient import imagery
    ctl("auto", "off")
    sat = next(m for m in wa.monitors() if m.height > m.width)
    real = next(f for f in imagery.we_files(2) if Path(f).is_file())
    other = next(str(f) for f in sorted((ROOT / "wallpapers/program").glob("*.a.mp4"))
                 if "GeoColor" in f.name and os.path.normcase(str(f)) != os.path.normcase(real))
    d = tempfile.mkdtemp()
    cfg = Path(d, "config.json")
    def name(f):
        cfg.write_text(json.dumps({"u": {"general": {"wallpaperconfig": {"selectedwallpapers": {
            "Monitor2": {"file": f}}}}}}), encoding="utf-8")
    def portrait():
        im = ImageGrab.grab(all_screens=True)
        return np.asarray(im.crop(sat.rect).convert("RGB")).astype(int)
    name(real)
    env = dict(os.environ, SATAMB_WE_CONFIG=str(cfg))
    v = subprocess.Popen([sys.executable, str(ROOT / "scripts/ambient/viewer.py"), "--check-seconds", "2",
                          "--max-seconds", "40"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         creationflags=0x08000000)
    wait_for(lambda: viewer_visible(), 15)
    time.sleep(3)
    a = portrait(); shot("refresh_before")
    name(other)
    t0 = time.perf_counter()
    changed = wait_for(lambda: np.abs(portrait() - a).mean() > 8, 15, step=0.5)
    b = portrait(); shot("refresh_after")
    record("new imagery published while showing is swapped in", changed is not None,
           seconds_to_swap=round(changed or -1, 1), mean_abs_change=round(float(np.abs(b - a).mean()), 1),
           from_=Path(real).name, to=Path(other).name)
    name(str(Path(d, "missing.a.mp4")))
    time.sleep(6)
    c = portrait()
    record("missing new imagery keeps the last valid imagery on screen",
           bool(viewer_visible()) and (c.sum(axis=2) > 30).mean() > 0.02 and np.abs(c - b).mean() < 40,
           nonblack_fraction=round(float((c.sum(axis=2) > 30).mean()), 3))
    send(move(40, 0)); wait_for(lambda: not viewer_visible(), 3); send(move(-40, 0))
    out = v.communicate(timeout=10)[0]
    record("viewer log shows both sources", Path(other).name in out, log_tail=out.strip().splitlines()[-4:])


def main():
    wa.set_dpi_aware()
    mode = sys.argv[1] if len(sys.argv) > 1 else "manual"
    if not user32.FindWindowW(ui.HOST_CLASS, None):
        print("host not running: python scripts/ambient/ambient_ctl.py start")
        return 2
    {"manual": manual, "auto": lambda: auto(int(sys.argv[2])), "suppress": lambda: suppress(int(sys.argv[2])),
     "failure": failure, "refresh": refresh}[mode]()
    EVID.mkdir(parents=True, exist_ok=True)
    out = EVID / f"acceptance_{mode}_{datetime.now().strftime('%Y%m%dT%H%M%S')}.json"
    out.write_text(json.dumps({"mode": mode, "at": datetime.now().astimezone().isoformat(timespec="seconds"),
                               "results": results}, indent=2, default=str), encoding="utf-8")
    print("evidence:", out.relative_to(ROOT))
    return 0 if all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
