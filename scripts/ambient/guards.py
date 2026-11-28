"""Automatic-activation gate. Pure decision over a probe snapshot so the policy is testable without a desktop.
Bias: any doubt blocks. A missed showing costs nothing; an activation over someone who is still watching costs trust."""

ES_DISPLAY_REQUIRED = 0x2


def probe(settings, own_pid=None):
    """Gather the live signals. Each probe that fails reports None, and the gate treats None as 'cannot tell'."""
    from scripts.ambient import winapi as wa
    p = {}
    for key, fn in (("idle_s", wa.idle_seconds), ("quns", wa.notification_state), ("exec_state", wa.execution_state),
                    ("screensaver", wa.screensaver_running), ("remote", wa.remote_session)):
        try:
            p[key] = fn()
        except Exception:
            p[key] = None
    try:
        p["fullscreen"] = [{k: v for k, v in f.items() if k != "hwnd"} for f in wa.fullscreen_windows(own_pid)] \
            if settings.get("suppress_on_fullscreen_window", True) else []
    except Exception:
        p["fullscreen"] = None
    watch = {n.lower() for n in settings.get("suppress_processes", [])}
    try:
        p["watched_processes"] = sorted(watch & wa.running_process_names()) if watch else []
    except Exception:
        p["watched_processes"] = None
    return p


def blockers(p, settings, session):
    """Reasons automatic activation must not happen now. Empty list = clear to activate.
    session: {"locked": bool, "display_on": bool|None, "suspended": str|None, "since_wake_s": float}."""
    r = []
    if not settings.get("auto_enabled", False):
        r.append("auto disabled")
    if session.get("suspended"):
        r.append(session["suspended"])
    if session.get("locked"):
        r.append("session locked")
    if session.get("display_on") is False:
        r.append("display off or dimmed")
    idle_needed = float(settings.get("idle_seconds", 300))
    if p.get("idle_s") is None:
        r.append("idle time unreadable")
    elif p["idle_s"] < idle_needed:
        r.append(f"idle {p['idle_s']:.0f}s < {idle_needed:.0f}s")
    since_wake = session.get("since_wake_s")
    if since_wake is not None and since_wake < idle_needed + float(settings.get("rearm_after_wake_s", 0)):
        r.append(f"{since_wake:.0f}s since host start, resume, unlock or display-on")
    q = p.get("quns")
    if q is None:
        r.append("notification state unreadable")
    elif q != "accepts_notifications":
        r.append(f"windows reports {q}")
    if settings.get("suppress_on_display_required", True):
        es = p.get("exec_state")
        if es is None:
            r.append("power requests unreadable")
        elif es & ES_DISPLAY_REQUIRED:
            r.append("an application is holding the display on (video, call or presentation)")
    fs = p.get("fullscreen")
    if fs is None:
        r.append("window scan failed")
    elif fs:
        r.append("fullscreen window: " + ", ".join(sorted({f.get('exe') or f.get('class') or '?' for f in fs})))
    if p.get("screensaver"):
        r.append("screensaver running")
    if p.get("remote") is None or p.get("remote"):
        r.append("remote desktop session" if p.get("remote") else "remote state unreadable")
    wp = p.get("watched_processes")
    if wp is None:
        r.append("process scan failed")
    elif wp:
        r.append("sharing/remote-control process running: " + ", ".join(wp))
    return r
