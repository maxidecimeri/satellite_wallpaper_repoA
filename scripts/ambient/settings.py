"""Ambient settings: tracked defaults in config/runtime_config.json ("ambient" block), operator overrides in
config/ambient_state.json (untracked, written by ambient_ctl). Effective value = override if present, else default."""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RUNTIME_CFG = ROOT / "config" / "runtime_config.json"
STATE = ROOT / "config" / "ambient_state.json"
LOG = ROOT / "logs" / "ambient.log"

DEFAULTS = {
    "auto_enabled": True,
    "idle_seconds": 300,
    "hotkey_candidates": ["ctrl+alt+shift+f12", "ctrl+alt+shift+f11", "ctrl+alt+shift+f10"],
    "move_threshold_px": 12,
    "arm_quiet_ms": 400,
    "suppress_on_display_required": True,
    "suppress_on_fullscreen_window": True,
    "suppress_processes": ["cpthost.exe", "quickassist.exe", "remoting_desktop.exe"],
    "rearm_after_wake_s": 0,
    "poll_seconds": 2.0,
    "imagery_check_seconds": 5.0,
    "viewer_heartbeat_timeout_s": 4.0,
}
OVERRIDABLE = {"auto_enabled", "idle_seconds", "hotkey", "suspended_until", "suspended_logon", "quit_logon"}


def log(msg, who="ambient"):
    line = f"{datetime.now().isoformat(timespec='seconds')} [{who}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def atomic_write(path, text):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def defaults(cfg_path=RUNTIME_CFG):
    d = dict(DEFAULTS)
    try:
        d.update(json.loads(Path(cfg_path).read_text(encoding="utf-8")).get("ambient", {}))
    except (OSError, json.JSONDecodeError):
        pass
    return d


def load_state(path=STATE):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state, path=STATE):
    atomic_write(path, json.dumps({k: v for k, v in state.items() if k in OVERRIDABLE}, indent=2))


def effective(cfg_path=RUNTIME_CFG, state_path=STATE):
    e = defaults(cfg_path)
    e.update(load_state(state_path))
    return e


def suspension(eff, now, logon):
    """None if not suspended, else a human reason. Timed suspensions lapse on their own; a 'until next login'
    suspension is keyed to the logon it was set in."""
    if eff.get("suspended_logon") and eff["suspended_logon"] == logon:
        return "suspended until next login"
    until = eff.get("suspended_until")
    if until:
        try:
            t = datetime.fromisoformat(until)
            if now < t:
                return f"suspended until {t.isoformat(timespec='minutes')}"
        except ValueError:
            pass
    return None


def suspend(state, how, now, logon):
    state.pop("suspended_until", None)
    state.pop("suspended_logon", None)
    if how == "login":
        state["suspended_logon"] = logon
    else:
        minutes = {"30m": 30, "1h": 60}.get(how)
        if minutes is None:
            minutes = int(how.rstrip("m"))
        state["suspended_until"] = (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    return state


def resume(state):
    state.pop("suspended_until", None)
    state.pop("suspended_logon", None)
    return state


# ---------- hotkeys ----------
MODS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000


def parse_hotkey(spec):
    """'ctrl+alt+shift+f12' -> (modifiers, virtual key). Raises ValueError on anything it does not understand."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"hotkey needs at least one modifier: {spec!r}")
    mods = 0
    for p in parts[:-1]:
        if p not in MODS:
            raise ValueError(f"unknown modifier {p!r} in {spec!r}")
        mods |= MODS[p]
    k = parts[-1]
    if len(k) == 1 and k.isalnum():
        vk = ord(k.upper())
    elif k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        vk = 0x70 + int(k[1:]) - 1
    elif k in ("pause", "scrolllock"):
        vk = {"pause": 0x13, "scrolllock": 0x91}[k]
    else:
        raise ValueError(f"unknown key {k!r} in {spec!r}")
    return mods, vk
