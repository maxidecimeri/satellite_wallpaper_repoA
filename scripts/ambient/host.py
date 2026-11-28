#!/usr/bin/env python3
"""Ambient host: one per logon. Owns the global hotkey, watches idle time and the suppression signals, and starts
and supervises the viewer process. Holds no window on screen itself (a hidden top-level window receives hotkey,
session, power and command messages). Costs one cheap idle read every poll; the heavier probes only run once the
idle threshold has been reached.

Failure separation: the viewer is a separate process in a kill-on-close job. A viewer crash or hang is logged,
killed and backed off; it never touches the wallpaper pipeline, and the pipeline's failures only show up here as
'keep the last imagery'. If the host dies, the job closes and the viewer (and its decoders) die with it."""
import ctypes
import ctypes.wintypes as w
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ambient import winapi as wa
from scripts.ambient import win32ui as ui
from scripts.ambient import guards
from scripts.ambient import settings as st

user32, kernel32 = ui.user32, ui.kernel32
STATUS = ROOT / "logs" / "ambient_status.json"
VIEWER = ROOT / "scripts" / "ambient" / "viewer.py"
MUTEX_NAME = "Local\\SatWallpaperAmbientHost"
HOTKEY_ID = 0xA7B1
TIMER_POLL = 1
CREATE_NO_WINDOW = 0x08000000
PBT_APMSUSPEND, PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC, PBT_POWERSETTINGCHANGE = 0x4, 0x7, 0x12, 0x8013
WTS_CONSOLE_CONNECT, WTS_CONSOLE_DISCONNECT, WTS_REMOTE_CONNECT, WTS_REMOTE_DISCONNECT = 1, 2, 3, 4
WTS_SESSION_LOCK, WTS_SESSION_UNLOCK = 7, 8
FAILURE_BACKOFF_S = (60, 300, 1800)


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [("PowerSetting", wa.GUID), ("DataLength", w.DWORD), ("Data", ctypes.c_ubyte * 4)]


def tool(name):
    return shutil.which(name) or name


class Host:
    def __init__(self):
        self.logon = wa.logon_id()
        self.eff = st.effective()
        self.viewer = None          # subprocess.Popen
        self.viewer_hwnd = None
        self.viewer_reason = None
        self.viewer_started = None
        self.viewer_exit = None     # (monotonic, reason)
        self.viewer_failures = 0
        self.backoff_until = 0.0
        self.locked = False
        self.display_on = None
        self.wake_at = time.monotonic()
        self.hotkey = None
        self.hotkey_conflicts = []
        self.last_block = None
        self.last_status = None
        self.job = ui.kill_on_close_job()
        self.proc = ui.WNDPROC(self.wndproc)
        ui.make_class(ui.HOST_CLASS, self.proc, background_black=False)
        # Top-level (not message-only) so it receives the WM_POWERBROADCAST suspend/resume broadcasts. Never shown.
        self.hwnd = user32.CreateWindowExW(ui.WS_EX_TOOLWINDOW, ui.HOST_CLASS, "Satellite ambient host", 0,
                                           0, 0, 0, 0, None, None, kernel32.GetModuleHandleW(None), None)
        self.ffmpeg, self.ffprobe = tool("ffmpeg"), tool("ffprobe")

    # ---------- setup ----------
    def register(self):
        wa.wtsapi32.WTSRegisterSessionNotification(self.hwnd, 0)
        self._pwr = []
        for g in (wa.GUID_CONSOLE_DISPLAY_STATE,):
            guid = wa.GUID.parse(g)
            self._pwr.append((guid, user32.RegisterPowerSettingNotification(self.hwnd, ctypes.addressof(guid), 0)))
        self.register_hotkey()
        user32.SetTimer(self.hwnd, TIMER_POLL, int(float(self.eff.get("poll_seconds", 2.0)) * 1000), None)
        dot = wa.display_off_timeout_s()
        idle = float(self.eff.get("idle_seconds", 300))
        if dot and idle >= dot:
            st.log(f"WARNING: idle threshold {idle:.0f}s >= Windows display-off timeout {dot}s; the monitors turn "
                   f"off before ambient can appear. Lower the threshold or lengthen the display timeout.", "host")

    def register_hotkey(self):
        if self.hotkey:
            user32.UnregisterHotKey(self.hwnd, HOTKEY_ID)
            self.hotkey = None
        wanted = [self.eff["hotkey"]] if self.eff.get("hotkey") else list(self.eff.get("hotkey_candidates", []))
        self.hotkey_conflicts = []
        for spec in wanted:
            try:
                mods, vk = st.parse_hotkey(spec)
            except ValueError as e:
                st.log(f"hotkey {spec!r} invalid: {e}", "host")
                continue
            if user32.RegisterHotKey(self.hwnd, HOTKEY_ID, mods | st.MOD_NOREPEAT, vk):
                self.hotkey = spec
                st.log(f"hotkey {spec} registered" + (f" (taken: {', '.join(self.hotkey_conflicts)})"
                                                     if self.hotkey_conflicts else ""), "host")
                return
            err = ctypes.get_last_error()
            self.hotkey_conflicts.append(spec)
            st.log(f"hotkey {spec} unavailable (error {err}: already registered by another program)", "host")
        st.log("no hotkey registered; manual mode available through ambient_ctl only", "host")

    # ---------- viewer ----------
    def viewer_running(self):
        return self.viewer is not None and self.viewer.poll() is None

    def start_viewer(self, reason):
        if self.viewer_running():
            return
        cmd = [sys.executable, str(VIEWER), "--reason", reason, "--parent-pid", str(os.getpid()),
               "--move-threshold", str(int(self.eff.get("move_threshold_px", 12))),
               "--arm-quiet-ms", str(int(self.eff.get("arm_quiet_ms", 400))),
               "--check-seconds", str(float(self.eff.get("imagery_check_seconds", 5.0))),
               "--ffmpeg", self.ffmpeg, "--ffprobe", self.ffprobe]
        if self.eff.get("max_view_seconds"):
            cmd += ["--max-seconds", str(float(self.eff["max_view_seconds"]))]
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                 creationflags=CREATE_NO_WINDOW, cwd=str(ROOT), text=True, bufsize=1)
        except OSError as e:
            st.log(f"viewer failed to start: {e}", "host")
            self.note_failure()
            return
        ui.assign(self.job, p)
        self.viewer, self.viewer_hwnd, self.viewer_reason = p, None, reason
        self.viewer_started = time.monotonic()
        self.viewer_exit = None
        self.unresponsive_since = None
        threading.Thread(target=self.read_viewer, args=(p,), daemon=True).start()
        st.log(f"viewer started ({reason}), pid {p.pid}", "host")

    def read_viewer(self, p):
        reason = None
        for line in p.stdout:
            line = line.strip()
            if line.startswith("READY "):
                try:
                    self.viewer_hwnd = int(line.split()[1])
                except ValueError:
                    pass
            elif line.startswith("EXIT "):
                reason = line[5:]
                self.viewer_exit = (time.monotonic(), reason)   # stamped when the viewer hid, not when it exited
        p.wait()
        if not reason:
            self.viewer_exit = (time.monotonic(), f"exit code {p.returncode}")

    def kill_viewer(self):
        """Kill the whole viewer tree. The venv python.exe is a launcher that runs the real interpreter as a child,
        so killing the Popen handle alone could leave the real viewer (and its windows) running. The job holds the
        entire tree."""
        ui.kernel32.TerminateJobObject(self.job, 1)
        if self.viewer and self.viewer.poll() is None:
            try:
                self.viewer.kill()
            except OSError:
                pass

    def stop_viewer(self, why):
        p = self.viewer
        if not (p and p.poll() is None):
            return
        if self.viewer_hwnd:
            user32.PostMessageW(self.viewer_hwnd, ui.WM_CLOSE, 0, 0)
            try:
                p.wait(1.5)
            except subprocess.TimeoutExpired:
                pass
        if p.poll() is None:
            self.kill_viewer()
        st.log(f"viewer stopped: {why}", "host")

    def note_failure(self):
        self.viewer_failures += 1
        wait = FAILURE_BACKOFF_S[min(self.viewer_failures, len(FAILURE_BACKOFF_S)) - 1]
        self.backoff_until = time.monotonic() + wait
        st.log(f"viewer failure #{self.viewer_failures}; automatic activation paused {wait}s", "host")

    def supervise(self):
        p = self.viewer
        if p is None:
            return
        if p.poll() is not None:
            t, reason = self.viewer_exit or (time.monotonic(), f"exit code {p.returncode}")
            ran = t - (self.viewer_started or t)
            ok = p.returncode == 0 and reason and reason != "internal error"
            st.log(f"viewer exited after {ran:.1f}s: {reason}", "host")
            if ok:
                self.viewer_failures = 0
            else:
                self.note_failure()
            self.viewer = None
            self.viewer_exit = (t, reason)
            return
        now = time.monotonic()
        if self.viewer_hwnd is None:
            if now - self.viewer_started > 20:
                st.log("viewer never became ready; killing it", "host")
                self.kill_viewer()
            return
        # Short probe so the host's own loop (and the hotkey) never waits long; kill after a sustained stall.
        res = ctypes.c_size_t(0)
        alive = user32.SendMessageTimeoutW(self.viewer_hwnd, 0, 0, 0, ui.SMTO_ABORTIFHUNG, 1000, ctypes.byref(res))
        if alive:
            self.unresponsive_since = None
            return
        self.unresponsive_since = self.unresponsive_since or now
        if now - self.unresponsive_since >= float(self.eff.get("viewer_heartbeat_timeout_s", 4)):
            st.log("viewer not responding; killing it so no unresponsive surface stays on screen", "host")
            self.unresponsive_since = None
            self.kill_viewer()

    # ---------- policy ----------
    def session(self):
        return {"locked": self.locked, "display_on": self.display_on,
                "suspended": st.suspension(self.eff, datetime.now().astimezone(), self.logon),
                "since_wake_s": time.monotonic() - self.wake_at}

    def poll(self):
        self.supervise()
        if self.viewer_running():
            self.write_status()
            return
        idle_needed = float(self.eff.get("idle_seconds", 300))
        idle = wa.idle_seconds()
        if not self.eff.get("auto_enabled") or idle < idle_needed or time.monotonic() < self.backoff_until:
            if self.last_block and idle < idle_needed:
                self.last_block = None
            self.write_status(idle=idle)
            return
        p = guards.probe(self.eff)
        block = guards.blockers(p, self.eff, self.session())
        if block:
            key = "; ".join(block)
            if re.sub(r"\d+", "#", key) != re.sub(r"\d+", "#", self.last_block or ""):
                st.log(f"idle {p.get('idle_s', 0):.0f}s but not activating: {key}", "host")
                self.last_block = key
            self.write_status(idle=idle, blockers=block)
            return
        self.last_block = None
        self.start_viewer("auto")
        self.write_status(idle=idle)

    def manual_toggle(self, source):
        if self.viewer_running():
            self.stop_viewer(f"{source} toggle")
            return
        # Pressing the hotkey to leave: its first modifier key already dismissed the viewer a moment ago (a chord
        # takes well under 0.6 s). Do not reopen.
        if (self.viewer_exit and self.viewer_exit[1] == "keyboard or other input"
                and time.monotonic() - self.viewer_exit[0] < 0.6):
            return
        if self.locked:
            return
        self.start_viewer("manual")

    # ---------- status ----------
    def status(self, idle=None, blockers=None):
        e = self.eff
        return {
            "pid": os.getpid(), "logon": self.logon, "hotkey": self.hotkey, "hotkey_conflicts": self.hotkey_conflicts,
            "auto_enabled": bool(e.get("auto_enabled")), "idle_seconds_threshold": e.get("idle_seconds"),
            "suspended": st.suspension(e, datetime.now().astimezone(), self.logon),
            "viewer": {"running": self.viewer_running(), "reason": self.viewer_reason if self.viewer_running() else None,
                       "pid": self.viewer.pid if self.viewer_running() else None,
                       "last_exit": self.viewer_exit[1] if self.viewer_exit else None,
                       "failures": self.viewer_failures},
            "locked": self.locked, "display_on": self.display_on,
            "display_off_timeout_s": wa.display_off_timeout_s(),
            "idle_s": round(idle if idle is not None else wa.idle_seconds(), 1),
            "blockers": blockers if blockers is not None else (self.last_block.split("; ") if self.last_block else None),
        }

    def write_status(self, idle=None, blockers=None, force=False):
        s = self.status(idle, blockers)
        cmp = re.sub(r"\d+", "#", json.dumps({k: v for k, v in s.items() if k != "idle_s"}, sort_keys=True))
        if force or cmp != self.last_status:
            self.last_status = cmp
            s["written_at"] = datetime.now().isoformat(timespec="seconds")
            try:
                st.atomic_write(STATUS, json.dumps(s, indent=2))
            except OSError:
                pass

    # ---------- messages ----------
    def command(self, c):
        cmd = (c or {}).get("cmd")
        st.log(f"command: {cmd}", "host")
        if cmd == "show":
            if not self.viewer_running():
                self.start_viewer("manual")
        elif cmd == "hide":
            self.stop_viewer("command")
        elif cmd == "toggle":
            self.manual_toggle("command")
        elif cmd == "reload":
            old_hotkey = (self.eff.get("hotkey"), tuple(self.eff.get("hotkey_candidates", [])))
            self.eff = st.effective()
            if (self.eff.get("hotkey"), tuple(self.eff.get("hotkey_candidates", []))) != old_hotkey:
                self.register_hotkey()
            self.backoff_until, self.viewer_failures = 0.0, 0
        elif cmd == "quit":
            self.stop_viewer("quit")
            user32.PostQuitMessage(0)
        elif cmd != "status":
            return 2
        self.write_status(force=True)
        return 1

    def wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == ui.WM_TIMER and wp == TIMER_POLL:
                self.poll()
                return 0
            if msg == ui.WM_HOTKEY and wp == HOTKEY_ID:
                self.manual_toggle("hotkey")
                return 0
            if msg == ui.WM_COPYDATA:
                return self.command(ui.read_command(lp))
            if msg == ui.WM_WTSSESSION_CHANGE:
                if wp == WTS_SESSION_LOCK:
                    self.locked = True
                    self.stop_viewer("session locked")
                elif wp == WTS_SESSION_UNLOCK:
                    self.locked = False
                    self.wake_at = time.monotonic()
                elif wp in (WTS_CONSOLE_DISCONNECT, WTS_REMOTE_CONNECT, WTS_REMOTE_DISCONNECT, WTS_CONSOLE_CONNECT):
                    self.stop_viewer("session connection changed")
                    self.wake_at = time.monotonic()
                st.log(f"session change {wp}", "host")
                return 0
            if msg == ui.WM_POWERBROADCAST:
                if wp == PBT_APMSUSPEND:
                    self.stop_viewer("system suspending")
                elif wp in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                    self.wake_at = time.monotonic()
                    st.log("resumed from sleep", "host")
                elif wp == PBT_POWERSETTINGCHANGE and lp:
                    pbs = ctypes.cast(lp, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                    state = pbs.Data[0]   # 0 off, 1 on, 2 dimmed
                    on = state == 1
                    if not on:
                        self.stop_viewer("display off" if state == 0 else "display dimmed")
                    elif self.display_on is False:
                        self.wake_at = time.monotonic()
                    if self.display_on is not None and self.display_on != on:
                        st.log(f"display {'on' if on else ('off' if state == 0 else 'dimmed')}", "host")
                    self.display_on = on
                return 1
            if msg == ui.WM_DISPLAYCHANGE:
                st.log("display configuration changed", "host")
        except Exception as e:
            st.log(f"error handling message {msg:#x}: {e!r}", "host")
        return user32.DefWindowProcW(hwnd, msg, wp, lp)


def main():
    wa.set_dpi_aware()
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        st.log("another ambient host is already running in this session; exiting", "host")
        return 0
    eff = st.effective()
    if eff.get("quit_logon") == wa.logon_id() and "--force" not in sys.argv:
        st.log("ambient was quit for this login; not starting until next login (ambient_ctl start overrides)", "host")
        return 0
    h = Host()
    h.register()
    st.log(f"host started pid {os.getpid()}; auto={'on' if h.eff.get('auto_enabled') else 'off'}, "
           f"idle {h.eff.get('idle_seconds')}s, display-off timeout {wa.display_off_timeout_s()}s", "host")
    h.write_status(force=True)
    try:
        ui.pump()
    finally:
        h.stop_viewer("host exiting")
        user32.UnregisterHotKey(h.hwnd, HOTKEY_ID)
        st.log("host stopped", "host")
        try:
            s = json.loads(STATUS.read_text(encoding="utf-8"))
            s.update(pid=None, viewer={"running": False}, stopped_at=datetime.now().isoformat(timespec="seconds"))
            st.atomic_write(STATUS, json.dumps(s, indent=2))
        except Exception:
            pass
        kernel32.CloseHandle(mutex)
    return 0


if __name__ == "__main__":
    sys.exit(main())
