#!/usr/bin/env python3
"""Display tick: plays the prepared program on the satellite monitor. Mechanically dumb: never plans, fetches or
renders. Picks the item the prepared proposal allocates to this minute, switches Wallpaper Engine to that item's
prepared slot, reads WE's config back, and only then records it as displayed. Scheduled item missing, program being
prepared, or switch unconfirmed: hold what is showing. No fresh program: production GeoColor.
Seen vs completed: an appearance (proposal:role:view) is recorded once when confirmed on screen; a lesson counts as
completed only after its appearance has been on screen for COMPLETE_FRACTION of its allocated minutes."""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "render"))
from slots import atomic_write, load_state, program_lock
sys.path.insert(0, str(ROOT / "scripts" / "display"))
from surfaces import load_surfaces, allocate, surface

FLAG = ROOT / "config" / "scheduler.enabled"
PREPARED = ROOT / "proposals" / "prepared" / "latest.json"
PROGRAM_DIR = ROOT / "wallpapers" / "program"
PROGRAM_STATE = PROGRAM_DIR / "display_state.json"
LOCK = PROGRAM_DIR / ".program.lock"
PROD_VIEW = "GOES-19_East_752W_Full_Disk_GeoColor_CIRA"
PROD_POINTER = ROOT / "wallpapers" / f"{PROD_VIEW}.prepared.txt"
PROD_STATE = ROOT / "wallpapers" / "display_state.json"
PLANNER_STATE = ROOT / "config" / "planner_state.json"
CATALOG = ROOT / "config" / "rammb_catalog.json"
LIVE_FOCUS = ROOT / "wallpapers" / "live_focus.json"
LOG = ROOT / "logs" / "display.log"
WE_EXE = r"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\wallpaper64.exe"
WE_CONFIG = Path(r"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\config.json")
def satellite_surface():
    """Which surface carries the satellite role this tick, and its WE monitor number (executor detail)."""
    inv = load_surfaces()
    plan = allocate({"layout": "one_satellite", "satellite": {}}, inv)
    sid = next(a["surface"] for a in plan if a["role"] == "satellite")
    mon = surface(inv, sid)["we_monitor"]
    if mon is None: raise RuntimeError(f"surface {sid} has no Wallpaper Engine monitor number")
    return sid, mon
STALE_MIN = 90
CONFIRM_TIMEOUT = 30
HISTORY_DAYS = 7
COMPLETE_FRACTION = 0.8

def log(msg):
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line)
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def norm(p):
    return os.path.normcase(os.path.normpath(str(p)))

def slot_of(p):
    n = norm(p)
    return "a" if n.endswith(".a.mp4") else "b" if n.endswith(".b.mp4") else "legacy"

def we_showing(monitor):
    try:
        cfg = json.loads(WE_CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    found = []
    def walk(n):
        if isinstance(n, dict):
            sw = n.get("selectedwallpapers")
            m = sw.get(f"Monitor{monitor}") if isinstance(sw, dict) else None
            if isinstance(m, dict) and "file" in m:
                found.append(m["file"])
            for v in n.values(): walk(v)
        elif isinstance(n, list):
            for v in n: walk(v)
    walk(cfg)
    return found

def pick(prep, now):
    items = [i for i in prep["items"] if i.get("duration_min")]
    total = sum(i["duration_min"] for i in items)
    if not total:
        return None, 0, 0
    elapsed = ((now - datetime.fromisoformat(prep["prepared_at_local"])).total_seconds() / 60) % total
    acc = 0
    for i in items:
        acc += i["duration_min"]
        if elapsed < acc:
            return i, elapsed, total
    return items[-1], elapsed, total

def appearance_id(prep, item):
    return f"{prep['proposal_id']}:{item['role']}:{item['observation_spec']['view_key']}"

def record_production(target, now):
    st = load_state(PROD_STATE); vs = st.setdefault(PROD_VIEW, {})
    vs.update(displayed=slot_of(target), displayed_path=str(target),
              displayed_at=now.isoformat(timespec="seconds"), confirmation="confirmed")
    atomic_write(PROD_STATE, json.dumps(st, indent=2))

def record_seen(target, item, prep, now):
    """Once per appearance: program slot state, planner viewing history, live focus. Never marks completion."""
    spec = item["observation_spec"]; vk = spec["view_key"]; stamp = now.isoformat(timespec="seconds")
    st = load_state(PROGRAM_STATE); vs = st.setdefault(vk, {})
    vs.update(displayed=slot_of(target), displayed_path=str(target), displayed_at=stamp,
              confirmation="confirmed", appearance=appearance_id(prep, item))
    atomic_write(PROGRAM_STATE, json.dumps(st, indent=2))
    sat, sec, prod = spec["satellite"], spec["sector"], spec["product"]
    try:
        fam = json.loads(CATALOG.read_text(encoding="utf-8"))["satellites"][sat]["products"][prod]["family"]
    except Exception:
        fam = None
    ps = json.loads(PLANNER_STATE.read_text(encoding="utf-8")) if PLANNER_STATE.exists() else {}
    ps.setdefault("displayed", []); ps.setdefault("completed_lessons", [])
    now_utc = now.astimezone(timezone.utc)
    entries = [("view", f"{sat}/{sec}"), ("satellite", sat)] + ([("family", fam)] if fam else []) + ([("region", item["region"])] if item.get("region") else []) + ([("event", item["event_id"])] if item.get("event_id") else [])
    if item.get("lesson_id"):
        entries.append(("lesson", item["lesson_id"]))
    ps["displayed"] += [{"kind": k, "key": v, "at": now_utc.isoformat(timespec="seconds"), "role": item["role"],
                         "appearance": appearance_id(prep, item)} for k, v in entries]
    cutoff = now_utc - timedelta(days=HISTORY_DAYS)
    ps["displayed"] = [e for e in ps["displayed"] if datetime.fromisoformat(e["at"]) >= cutoff]
    atomic_write(PLANNER_STATE, json.dumps(ps, indent=2))
    atomic_write(LIVE_FOCUS, json.dumps({"proposal_id": prep["proposal_id"], "role": item["role"], "view_key": vk,
                                          "focus": item.get("focus"), "caption": item.get("caption"),
                                          "mp4": str(target), "since": stamp}, indent=2))

def maybe_complete(item, prep, now, dry):
    lid = item.get("lesson_id")
    if not lid:
        return
    vs = load_state(PROGRAM_STATE).get(item["observation_spec"]["view_key"], {})
    if vs.get("appearance") != appearance_id(prep, item) or not vs.get("displayed_at"):
        return
    seen = (now - datetime.fromisoformat(vs["displayed_at"])).total_seconds() / 60
    need = COMPLETE_FRACTION * item["duration_min"]
    ps = json.loads(PLANNER_STATE.read_text(encoding="utf-8")) if PLANNER_STATE.exists() else {}
    done = ps.setdefault("completed_lessons", [])
    if lid in done:
        return
    if seen < need:
        log(f"[SEEN] lesson {lid}: {seen:.0f} of {need:.0f} min needed for completion")
        return
    if dry:
        log(f"[PLAN] would mark lesson {lid} completed ({seen:.0f} min on screen)"); return
    done.append(lid); ps.setdefault("displayed", [])
    atomic_write(PLANNER_STATE, json.dumps(ps, indent=2))
    log(f"[COMPLETED] lesson {lid} after {seen:.0f} min on screen")

def switch(target, monitor):
    subprocess.run([WE_EXE, "-control", "openWallpaper", "-file", str(target), "-monitor", str(monitor)], capture_output=True)
    deadline = time.time() + CONFIRM_TIMEOUT
    while True:
        seen = we_showing(monitor)
        if any(norm(f) == norm(target) for f in seen):
            return True, seen
        if time.time() >= deadline:
            return False, seen
        time.sleep(2)

def tick(now, dry):
    sid, mon = satellite_surface()
    showing = we_showing(mon); current = showing[0] if showing else None
    try:
        prep = json.loads(PREPARED.read_text(encoding="utf-8"))
        age = (now - datetime.fromisoformat(prep["prepared_at_local"])).total_seconds() / 60
    except (OSError, json.JSONDecodeError, KeyError):
        prep, age = None, None
    if prep and age is not None and 0 <= age <= STALE_MIN:
        item, pos, total = pick(prep, now)
        mp4 = (item or {}).get("prepare", {}).get("mp4")
        if not item or item.get("status") != "prepared" or not mp4 or not Path(mp4).exists():
            why = "no allocatable item" if not item else item.get("prepare", {}).get("reason") or f"status {item.get('status')}, mp4 {mp4}"
            log(f"[HOLD] scheduled {(item or {}).get('role')} not playable ({why}); keeping {Path(current).name if current else 'nothing'}")
            return 0
        label = f"{item['role']} {item['observation_spec']['view_key']} (min {pos:.0f} of {total}, program {prep['proposal_id']})"
        if current and norm(current) == norm(mp4):
            vs = load_state(PROGRAM_STATE).get(item["observation_spec"]["view_key"], {})
            if vs.get("appearance") != appearance_id(prep, item):
                if dry:
                    log(f"[PLAN] would reconcile {label}: showing but not recorded")
                else:
                    record_seen(mp4, item, prep, now); log(f"[RECONCILED] {label}: already showing, recorded once")
            else:
                log(f"[KEEP] {label}")
            maybe_complete(item, prep, now, dry)
            return 0
        log(f"[{'PLAN' if dry else 'SWITCH'}] {label} -> {Path(mp4).name}")
        if dry:
            return 0
        ok, seen = switch(mp4, mon)
        if not ok:
            log(f"[UNCONFIRMED] WE not showing {Path(mp4).name} after {CONFIRM_TIMEOUT}s; observed {seen}; nothing recorded")
            return 1
        record_seen(mp4, item, prep, now)
        log(f"[ OK ] displayed confirmed: {Path(mp4).name}")
        return 0
    if not PROD_POINTER.exists():
        log("[HOLD] no fresh program and no production pointer; keeping what is showing")
        return 0
    target = PROD_POINTER.read_text(encoding="utf-8").strip()
    label = f"fallback production {PROD_VIEW} (program {'missing' if prep is None else f'age {age:.0f} min'})"
    if current and norm(current) == norm(target):
        log(f"[KEEP] {label}"); return 0
    log(f"[{'PLAN' if dry else 'SWITCH'}] {label} -> {Path(target).name}")
    if dry:
        return 0
    ok, seen = switch(target, mon)
    if not ok:
        log(f"[UNCONFIRMED] WE not showing {Path(target).name} after {CONFIRM_TIMEOUT}s; observed {seen}; nothing recorded")
        return 1
    record_production(target, now)
    log(f"[ OK ] displayed confirmed: {Path(target).name}")
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="say what would happen; switch and record nothing")
    ap.add_argument("--now", help="ISO local time to evaluate the timeline at (testing)")
    a = ap.parse_args()
    if not FLAG.exists() and not a.dry_run:
        return 0
    now = datetime.fromisoformat(a.now).astimezone() if a.now else datetime.now().astimezone()
    if a.dry_run:
        return tick(now, True)
    with program_lock(LOCK, "tick", wait_s=0) as held:
        if not held:
            log("[HOLD] program is being prepared; keeping what is showing this tick")
            return 0
        return tick(now, False)

if __name__ == "__main__":
    sys.exit(main())
