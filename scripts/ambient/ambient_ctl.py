#!/usr/bin/env python3
"""Operate the ambient viewing layer.

  ambient_ctl status                 what the host is doing, and why it is or is not activating
  ambient_ctl show | hide | toggle   manual viewing (same as the hotkey)
  ambient_ctl auto on|off            enable or disable automatic activation
  ambient_ctl idle <seconds>         inactivity threshold (default 300)
  ambient_ctl suspend 30m|1h|login   pause automatic activation; 'login' lasts until the next sign-in
  ambient_ctl resume                 end a suspension
  ambient_ctl hotkey <spec>|default  e.g. ctrl+alt+shift+f12; 'default' returns to the candidate list
  ambient_ctl stop                   terminate the viewing process now (host keeps running)
  ambient_ctl quit                   stop the host until the next login
  ambient_ctl start                  start the host now (also clears a 'quit')
  ambient_ctl reset                  drop every operator override (back to config/runtime_config.json)

Overrides persist in config/ambient_state.json; a running host picks them up immediately."""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ambient import settings as st
from scripts.ambient import win32ui as ui
from scripts.ambient.host import STATUS


def poke(cmd):
    r = ui.send_command(cmd)
    if r is None:
        print("host not running" + ("; the change takes effect when it starts" if cmd == "reload" else ""))
    return r


def update(fn):
    s = st.load_state()
    fn(s)
    st.save_state(s)
    poke("reload")


def start_host():
    from scripts.ambient import winapi as wa
    if ui.user32.FindWindowW(ui.HOST_CLASS, None):
        print("host already running")
        return
    s = st.load_state()
    s.pop("quit_logon", None)
    st.save_state(s)
    # python.exe with CREATE_NO_WINDOW (no console at all; the project avoids pythonw), its own process group, and out
    # of the caller's job where allowed so closing the calling terminal does not take the host with it.
    cmd = [sys.executable, str(ROOT / "scripts" / "ambient" / "host.py"), "--force"]
    base = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):  # + CREATE_BREAKAWAY_FROM_JOB, then without
        try:
            subprocess.Popen(cmd, cwd=str(ROOT), creationflags=flags, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            break
        except OSError:
            continue
    print("host starting")


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    now = datetime.now().astimezone()
    if cmd == "status":
        poke("status")
        try:
            print(STATUS.read_text(encoding="utf-8"))
        except OSError:
            print("no status yet")
        print("operator overrides:", json.dumps(st.load_state()))
    elif cmd in ("show", "hide", "toggle"):
        poke(cmd)
    elif cmd == "stop":
        poke("hide")
    elif cmd == "auto" and args and args[0] in ("on", "off"):
        update(lambda s: s.__setitem__("auto_enabled", args[0] == "on"))
    elif cmd == "idle" and args:
        secs = int(args[0])
        if not 10 <= secs <= 86400:
            print("idle threshold must be between 10 and 86400 seconds")
            return 2
        update(lambda s: s.__setitem__("idle_seconds", secs))
    elif cmd == "suspend" and args:
        from scripts.ambient import winapi as wa
        update(lambda s: st.suspend(s, args[0], now, wa.logon_id()))
    elif cmd == "resume":
        update(st.resume)
    elif cmd == "hotkey" and args:
        if args[0] == "default":
            update(lambda s: s.pop("hotkey", None))
        else:
            st.parse_hotkey(args[0])
            update(lambda s: s.__setitem__("hotkey", args[0].lower()))
    elif cmd == "quit":
        from scripts.ambient import winapi as wa
        s = st.load_state()
        s["quit_logon"] = wa.logon_id()
        st.save_state(s)
        poke("quit")
    elif cmd == "start":
        start_host()
    elif cmd == "reset":
        st.save_state({})
        poke("reload")
    else:
        print(__doc__)
        return 2
    if cmd not in ("status", "start"):
        print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
