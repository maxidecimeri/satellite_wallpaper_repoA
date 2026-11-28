#!/usr/bin/env python3
"""Resource use of the ambient layer: host at rest, then host + viewer + decoder while viewing.
CPU is process time over wall time (100% = one logical core). Writes docs/ambient/evidence/resources_*.json."""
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
from scripts.ambient import win32ui as ui

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi")
k32.OpenProcess.restype = w.HANDLE


class PMC(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]


def sample(pid):
    h = k32.OpenProcess(0x1000 | 0x0400 | 0x0010, False, pid)
    if not h:
        return None
    try:
        c, e, kt, ut = (w.FILETIME() for _ in range(4))
        k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut))
        cpu = ((kt.dwHighDateTime << 32 | kt.dwLowDateTime) + (ut.dwHighDateTime << 32 | ut.dwLowDateTime)) / 1e7
        m = PMC(); m.cb = ctypes.sizeof(PMC)
        psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb)
        return cpu, m.WorkingSetSize, m.PagefileUsage
    finally:
        k32.CloseHandle(h)


def children(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}' | "
                          "ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.Name }"], capture_output=True, text=True).stdout
    return [(int(l.split()[0]), l.split()[1]) for l in out.splitlines() if l.strip()]


def measure(pids, seconds):
    a = {p: sample(p) for p in pids}
    t = time.perf_counter()
    time.sleep(seconds)
    dt = time.perf_counter() - t
    b = {p: sample(p) for p in pids}
    return {p: {"cpu_pct": round(100 * (b[p][0] - a[p][0]) / dt, 2), "working_set_mb": round(b[p][1] / 2**20, 1),
                "private_mb": round(b[p][2] / 2**20, 1)} for p in pids if a.get(p) and b.get(p)}


def main():
    ui.send_command("status")
    st = json.loads((ROOT / "logs/ambient_status.json").read_text(encoding="utf-8"))
    host = st["pid"]
    rest_s = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    res = {"at": datetime.now().astimezone().isoformat(timespec="seconds")}
    res["host_at_rest"] = measure([host], rest_s)[host] | {"seconds": rest_s, "auto_enabled": st["auto_enabled"]}
    ui.send_command("show")
    time.sleep(5)
    procs = {host: "host"}
    todo = [(host, 0)]
    while todo:   # every descendant: venv launcher -> real viewer interpreter -> ffmpeg (+ console hosts)
        pid, depth = todo.pop()
        for c, n in children(pid):
            procs[c] = f"{'  ' * depth}{n}"
            todo.append((c, depth + 1))
    m = measure(list(procs), 20)
    ui.send_command("hide")
    res["viewing"] = {f"{procs[p]} ({p})": v for p, v in m.items()}
    res["viewing_total_cpu_pct"] = round(sum(v["cpu_pct"] for v in m.values()), 2)
    res["viewing_total_private_mb"] = round(sum(v["private_mb"] for v in m.values()), 1)
    out = ROOT / "docs/ambient/evidence" / f"resources_{datetime.now().strftime('%Y%m%dT%H%M%S')}.json"
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    print("evidence:", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
