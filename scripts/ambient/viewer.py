#!/usr/bin/env python3
"""Ambient viewer: one borderless, topmost, NON-ACTIVATING window per monitor showing the imagery the pipeline has
published for that monitor. It never takes focus, never moves, minimises or hides another window, and exits on the
first intentional input. Started and supervised by host.py; can be run alone for testing.

Dismissal without hooks: the windows cover every monitor, so pointer messages arrive here directly (moves beyond a
jitter threshold, any button, the wheel). Keyboard input is not delivered to a non-activating window; it is detected
as 'the session's last-input time advanced (GetLastInputInfo) and no mouse event did'. To tell sub-pixel mouse noise
apart from a keystroke, the viewer registers for raw MOUSE input (never keyboard) for as long as it is on screen; it
counts that a mouse event happened and sums its motion, and keeps nothing. The registration ends with the process.

stdout protocol (read by the host): 'READY <hwnd>' once visible, 'EXIT <reason>' on the way out."""
import argparse
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ambient import winapi as wa
from scripts.ambient import win32ui as ui
from scripts.ambient import imagery
from scripts.ambient.settings import log

user32, gdi32, kernel32 = ui.user32, ui.gdi32, ui.kernel32
CREATE_NO_WINDOW = 0x08000000
TIMER_INPUT, TIMER_IMAGERY, TIMER_LIMIT = 1, 2, 3
WM_FRAME = ui.WM_APP + 1
WM_INPUT = 0x00FF
RID_INPUT = 0x10000003
RIDEV_INPUTSINK = 0x100
MOUSE_MOVE_ABSOLUTE = 0x1


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT), ("dwFlags", w.DWORD), ("hwndTarget", w.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD), ("hDevice", w.HANDLE), ("wParam", w.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    # usButtonFlags/usButtonData live in a ULONG union after 2 bytes of padding; natural alignment reproduces that.
    _fields_ = [("usFlags", w.USHORT), ("_pad", w.USHORT), ("usButtonFlags", w.USHORT), ("usButtonData", w.USHORT),
                ("ulRawButtons", w.ULONG), ("lLastX", w.LONG), ("lLastY", w.LONG), ("ulExtraInformation", w.ULONG)]


class RAWINPUT_MOUSE(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), w.UINT, w.UINT]
user32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, ctypes.c_void_p, ctypes.POINTER(w.UINT), w.UINT]
user32.GetRawInputData.restype = w.UINT


def fit_image(path, size, fit):
    """Pillow equivalent of the desktop's fit modes, returned as top-down BGRA bytes of exactly `size`."""
    from PIL import Image, ImageOps
    W, H = size
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if fit in ("fill", "span"):
            out = ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.5))
        elif fit == "stretch":
            out = im.resize((W, H), Image.LANCZOS)
        elif fit == "fit":
            c = ImageOps.contain(im, (W, H), Image.LANCZOS)
            out = Image.new("RGB", (W, H))
            out.paste(c, ((W - c.width) // 2, (H - c.height) // 2))
        elif fit == "tile":
            out = Image.new("RGB", (W, H))
            for y in range(0, H, im.height):
                for x in range(0, W, im.width):
                    out.paste(im, (x, y))
        else:  # center
            out = Image.new("RGB", (W, H))
            out.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
        return out.convert("RGBA").tobytes("raw", "BGRA")


def probe_fps(ffprobe, path, default=2.0):
    """Stream frame rate (the pipeline renders at runtime_config fps, 2.0 by default)."""
    try:
        out = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=r_frame_rate", "-of", "default=nw=1:nk=1", path], capture_output=True,
                             text=True, timeout=10, creationflags=CREATE_NO_WINDOW).stdout.strip()
        num, _, den = out.partition("/")
        fps = float(num) / float(den or 1)
        return fps if 0.1 <= fps <= 120 else default
    except Exception:
        return default


def ffmpeg_filter(W, H, fit):
    if fit == "stretch":
        return f"scale={W}:{H}"
    if fit == "fit":
        return f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
    if fit == "center":
        return f"pad=max(iw\\,{W}):max(ih\\,{H}):(ow-iw)/2:(oh-ih)/2,crop={W}:{H}"
    return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"


class Surface:
    """One monitor: its window, its current source and the most recent frame."""

    def __init__(self, viewer, mon):
        self.v, self.mon = viewer, mon
        self.W, self.H = mon.width, mon.height
        self.frame = None
        self.source = None
        self.source_key = None
        self.proc = None
        self.reader = None
        self.gen = 0
        self.bmi = ui.BITMAPINFOHEADER(ctypes.sizeof(ui.BITMAPINFOHEADER), self.W, -self.H, 1, 32, 0, 0, 0, 0, 0, 0)
        self.hwnd = user32.CreateWindowExW(ui.WS_EX_TOPMOST | ui.WS_EX_TOOLWINDOW | ui.WS_EX_NOACTIVATE,
                                           ui.VIEW_CLASS, "Satellite ambient", ui.WS_POPUP,
                                           mon.left, mon.top, self.W, self.H, None, None,
                                           kernel32.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW")

    def show(self):
        user32.SetWindowPos(self.hwnd, ui.HWND_TOPMOST, self.mon.left, self.mon.top, self.W, self.H,
                            ui.SWP_NOACTIVATE | ui.SWP_SHOWWINDOW | ui.SWP_NOOWNERZORDER)

    def hide(self):
        user32.ShowWindow(self.hwnd, ui.SW_HIDE)

    def set_source(self, src):
        """Switch to a new source; the previous frame stays on screen until the new one has produced a frame.
        A source that cannot be read leaves the previous imagery in place (last valid imagery is retained)."""
        if src.kind == "none":
            if self.source is None:
                log(f"{self.mon.device}: no published imagery ({'; '.join(src.tried) or 'nothing configured'})", "viewer")
            return
        key = src.key()
        if key == self.source_key:
            return
        self.gen += 1
        gen = self.gen
        old = self.proc
        if src.kind == "image":
            try:
                frame = fit_image(src.path, (self.W, self.H), src.fit)
            except Exception as e:
                log(f"{self.mon.device}: keeping previous imagery, cannot read {src.path}: {e}", "viewer")
                return
            self.frame, self.proc = frame, None
            self._stop(old)
            user32.InvalidateRect(self.hwnd, None, False)
        else:
            # No -re: at 2 fps ffmpeg's real-time pacing withholds output until the decoder lookahead fills
            # (~7.5 s). Instead ffmpeg decodes ahead, blocks on the full pipe (idle), and _read paces the frames.
            # One decode and one filter thread: 2 fps needs no parallelism, and each extra thread holds full
            # frames in flight (measured 340 MB private with defaults, 171 MB like this; CPU halves too).
            fps = probe_fps(self.v.ffprobe, src.path)
            cmd = [self.v.ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1",
                   "-filter_threads", "1", "-stream_loop", "-1",
                   "-i", src.path, "-an", "-vf", ffmpeg_filter(self.W, self.H, src.fit), "-pix_fmt", "bgra",
                   "-f", "rawvideo", "pipe:1"]
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                     creationflags=CREATE_NO_WINDOW, bufsize=0)
            except OSError as e:
                log(f"{self.mon.device}: keeping previous imagery, ffmpeg failed to start: {e}", "viewer")
                return
            ui.assign(self.v.job, p)
            self.proc = p
            self.reader = threading.Thread(target=self._read, args=(p, gen, old, fps), daemon=True)
            self.reader.start()
        self.source, self.source_key = src, key
        log(f"{self.mon.device} {self.W}x{self.H}: {src.kind} from {src.origin}: {Path(src.path).name}", "viewer")

    def _read(self, p, gen, old, fps):
        n = self.W * self.H * 4
        first = True
        interval = 1.0 / fps
        due = time.monotonic()
        while True:
            buf = bytearray(n)
            view, got = memoryview(buf), 0
            while got < n:
                k = p.stdout.readinto(view[got:])
                if not k:
                    break
                got += k
            if got < n:
                break
            if gen != self.gen:
                break
            self.frame = bytes(buf)
            if first:
                first = False
                self._stop(old)
                self.v.first_frame.set()
            user32.PostMessageW(self.hwnd, WM_FRAME, 0, 0)
            due += interval
            delay = due - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                due = time.monotonic()
        if gen == self.gen and p.poll() is not None and p.returncode not in (0, None):
            log(f"{self.mon.device}: decoder exited {p.returncode}; holding last frame", "viewer")

    @staticmethod
    def _stop(p):
        if p and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass

    def paint(self):
        ps = ui.PAINTSTRUCT()
        hdc = user32.BeginPaint(self.hwnd, ctypes.byref(ps))
        f = self.frame
        if f is not None:
            gdi32.SetDIBitsToDevice(hdc, 0, 0, self.W, self.H, 0, 0, 0, self.H, f, ctypes.byref(self.bmi), 0)
        user32.EndPaint(self.hwnd, ctypes.byref(ps))

    def close(self):
        self.gen += 1
        self._stop(self.proc)
        user32.DestroyWindow(self.hwnd)


class Viewer:
    def __init__(self, a):
        self.a = a
        self.ffmpeg = a.ffmpeg
        self.ffprobe = a.ffprobe
        self.job = ui.kill_on_close_job()
        self.surfaces = []
        self.by_hwnd = {}
        self.armed = False
        self.shown_at = None
        self.arm_tick = None
        self.anchor = None
        self.last_cursor = None
        self.pointer_msg = False
        self.mouse_events = 0       # raw mouse events seen (a count; nothing else is kept)
        self.mouse_seen_at_poll = 0
        self.raw_dx = self.raw_dy = 0
        self.key_candidate = None
        self.exiting = False
        self.first_frame = threading.Event()
        self.topology = None
        self.proc = ui.WNDPROC(self.wndproc)
        ui.make_class(ui.VIEW_CLASS, self.proc)

    # ----- lifecycle -----
    def build(self):
        for s in self.surfaces:
            self.by_hwnd.pop(s.hwnd, None)
            s.close()
        mons = wa.monitors()
        self.topology = wa.topology_signature()
        self.surfaces = [Surface(self, m) for m in mons]
        for s in self.surfaces:
            self.by_hwnd[s.hwnd] = s
        self.refresh_sources()

    def refresh_sources(self):
        try:
            srcs = {s.device: s for s in imagery.resolve([x.mon for x in self.surfaces])}
        except Exception as e:
            log(f"imagery lookup failed, holding current imagery: {e}", "viewer")
            return
        for s in self.surfaces:
            src = srcs.get(s.mon.device)
            if src:
                s.set_source(src)

    def show(self):
        # Give sources a moment to produce a first frame so the reveal is the imagery, not a black flash.
        if any(s.source and s.source.kind == "video" for s in self.surfaces):
            self.first_frame.wait(2.0)
        for s in self.surfaces:
            s.show()
        self.shown_at = time.monotonic()
        self.arm_tick = wa.last_input_tick()
        self.arm_changed_at = time.monotonic()
        hwnd = self.surfaces[0].hwnd if self.surfaces else 0
        rid = RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd)   # generic desktop / mouse only
        if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)):
            log(f"raw mouse registration failed ({ctypes.get_last_error()}); sub-pixel jitter may dismiss", "viewer")
        user32.SetTimer(hwnd, TIMER_INPUT, 50, None)
        user32.SetTimer(hwnd, TIMER_IMAGERY, int(self.a.check_seconds * 1000), None)
        if self.a.max_seconds:
            user32.SetTimer(hwnd, TIMER_LIMIT, int(self.a.max_seconds * 1000), None)
        print(f"READY {hwnd}", flush=True)
        log(f"visible on {len(self.surfaces)} monitor(s) ({self.a.reason})", "viewer")

    def dismiss(self, reason):
        if self.exiting:
            return
        self.exiting = True
        for s in self.surfaces:
            s.hide()        # hide first: the desktop is back before anything else happens
        for s in self.surfaces:
            s.gen += 1
            Surface._stop(s.proc)
        log(f"dismissed: {reason}", "viewer")
        print(f"EXIT {reason}", flush=True)
        user32.PostQuitMessage(0)

    # ----- input -----
    def moved_far(self):
        x, y = wa.cursor_pos()
        ax, ay = self.anchor
        return (x - ax) ** 2 + (y - ay) ** 2 > self.a.move_threshold ** 2

    def on_raw_mouse(self, lp):
        ri = RAWINPUT_MOUSE()
        n = w.UINT(ctypes.sizeof(ri))
        if user32.GetRawInputData(lp, RID_INPUT, ctypes.byref(ri), ctypes.byref(n),
                                  ctypes.sizeof(RAWINPUTHEADER)) in (0, 0xFFFFFFFF):
            return
        if ri.header.dwType != 0:  # RIM_TYPEMOUSE
            return
        self.mouse_events += 1
        if not self.armed:
            return
        m = ri.mouse
        if m.usButtonFlags:
            return self.dismiss("pointer button or wheel")
        if not (m.usFlags & MOUSE_MOVE_ABSOLUTE):
            self.raw_dx += m.lLastX
            self.raw_dy += m.lLastY
            if self.raw_dx ** 2 + self.raw_dy ** 2 > self.a.move_threshold ** 2:
                return self.dismiss("pointer moved")

    def on_input_timer(self):
        now = time.monotonic()
        tick = wa.last_input_tick()
        if not self.armed:
            # Arm once input has been quiet for arm_quiet_ms (the hotkey's key-ups, the hand leaving the mouse),
            # never later than 3 s after the reveal.
            if tick != self.arm_tick:
                self.arm_tick, self.arm_changed_at = tick, now
            quiet = (now - self.arm_changed_at) * 1000 >= self.a.arm_quiet_ms
            if (quiet and now - self.shown_at >= 0.3) or now - self.shown_at >= 3.0:
                self.armed, self.arm_tick = True, tick
                self.anchor = self.last_cursor = wa.cursor_pos()
                self.pointer_msg = False
                self.raw_dx = self.raw_dy = 0
                self.mouse_seen_at_poll = self.mouse_events
            return
        cur = wa.cursor_pos()
        mouse_activity = cur != self.last_cursor or self.pointer_msg or self.mouse_events != self.mouse_seen_at_poll
        self.last_cursor, self.pointer_msg, self.mouse_seen_at_poll = cur, False, self.mouse_events
        if self.moved_far():
            return self.dismiss("pointer moved")
        if mouse_activity:
            self.key_candidate = None          # what moved the input clock was (at least partly) the mouse
            self.arm_tick = tick
            return
        if self.key_candidate is not None:
            # Second consecutive poll with input and no mouse event at all: a key (or pen, touch, gamepad).
            return self.dismiss("keyboard or other input")
        if tick != self.arm_tick:
            self.arm_tick = tick
            self.key_candidate = tick

    def wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == ui.WM_MOUSEACTIVATE:
                return ui.MA_NOACTIVATEANDEAT
            if msg == ui.WM_SETCURSOR:
                user32.SetCursor(None)
                return 1
            if msg == ui.WM_ERASEBKGND:
                s = self.by_hwnd.get(hwnd)
                return 1 if s and s.frame is not None else user32.DefWindowProcW(hwnd, msg, wp, lp)
            if msg == ui.WM_PAINT:
                s = self.by_hwnd.get(hwnd)
                if s:
                    s.paint()
                    return 0
            if msg == WM_FRAME:
                user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_INPUT:
                self.on_raw_mouse(lp)
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            if msg == ui.WM_MOUSEMOVE:
                self.pointer_msg = True
                if self.armed and self.moved_far():
                    self.dismiss("pointer moved")
                return 0
            if msg in ui.WM_BUTTONDOWNS or msg in (ui.WM_MOUSEWHEEL, ui.WM_MOUSEHWHEEL):
                if self.armed:
                    self.dismiss("pointer button or wheel")
                return 0
            if msg == ui.WM_TIMER:
                if wp == TIMER_INPUT:
                    self.on_input_timer()
                elif wp == TIMER_IMAGERY:
                    if wa.topology_signature() != self.topology:
                        self.on_topology()
                    else:
                        self.refresh_sources()
                elif wp == TIMER_LIMIT:
                    self.dismiss("time limit")
                return 0
            if msg in (ui.WM_DISPLAYCHANGE, ui.WM_DPICHANGED):
                self.on_topology()
                return 0
            if msg == ui.WM_CLOSE:
                self.dismiss("closed by host")
                return 0
        except Exception as e:  # never let a callback exception leave a window up
            log(f"error in window procedure: {e!r}", "viewer")
            self.dismiss("internal error")
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def on_topology(self):
        if self.exiting:
            return
        sig = wa.topology_signature()
        if sig == self.topology:
            return
        log(f"monitor topology changed; rebuilding surfaces ({len(sig)} monitor(s))", "viewer")
        old_first = self.surfaces[0].hwnd if self.surfaces else None
        if old_first:
            for t in (TIMER_INPUT, TIMER_IMAGERY, TIMER_LIMIT):
                user32.KillTimer(old_first, t)
        self.first_frame.clear()
        self.build()
        if not self.surfaces:
            return self.dismiss("no monitors")
        self.armed = False
        self.show()


def watch_parent(pid, hwnd_getter):
    """Exit with the host: if the host process ends for any reason, close the viewer."""
    h = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        return
    kernel32.WaitForSingleObject(h, 0xFFFFFFFF)
    hw = hwnd_getter()
    if hw:
        user32.PostMessageW(hw, ui.WM_CLOSE, 0, 0)
    else:
        os._exit(3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reason", default="manual")
    ap.add_argument("--parent-pid", type=int, default=0)
    ap.add_argument("--move-threshold", type=int, default=12)
    ap.add_argument("--arm-quiet-ms", type=int, default=400)
    ap.add_argument("--check-seconds", type=float, default=5.0)
    ap.add_argument("--max-seconds", type=float, default=0)
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--ffprobe", default="ffprobe")
    a = ap.parse_args()
    wa.set_dpi_aware()
    v = Viewer(a)
    if a.parent_pid:
        threading.Thread(target=watch_parent, args=(a.parent_pid, lambda: v.surfaces[0].hwnd if v.surfaces else None),
                         daemon=True).start()
    try:
        v.build()
        if not v.surfaces:
            print("EXIT no monitors", flush=True)
            return 2
        v.show()
        ui.pump()
    finally:
        for s in v.surfaces:
            try:
                s.close()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
