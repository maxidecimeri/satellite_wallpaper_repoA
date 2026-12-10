# Ambient viewing: validation evidence

C3, Windows 11 Pro 26200, three monitors (1920x1080, 1920x1080, 1080x1920 portrait), 2026-11-27 22:00–22:31 EST,
operator away (no human input during the runs). Synthetic input comes from `SendInput` in the test harness only.
Raw results: `docs/ambient/evidence/*.json`; harness: `scripts/ambient/tests/acceptance.py`, `measure.py`.

## Results against the commission's acceptance list

| # | Requirement | Result | Evidence |
|---|---|---|---|
| 1 | Automatic activation after the configured idle interval | **pass**: shortened threshold 30 s → shown at 31.0 s idle. Natural run, 120 s threshold, no synthetic input: shown exactly 120 s after the display came on (22:22:34) | `acceptance_auto_*221312`, `logs/ambient.log` 22:20:33–22:22:34 |
| 2 | Immediate dismissal on resumed activity | **pass**: pointer 20–36 ms, keyboard 90–143 ms, hotkey 10–12 ms, auto view 26 ms | `acceptance_manual_*223041`, `*221209`, `acceptance_auto_*` |
| 2a | Jitter tolerance | **pass**: 21 moves of ±1–2 counts over ~1 s do not dismiss. *First run failed* (sub-pixel motion read as a key); fixed by raw mouse input while visible (ADR) | `acceptance_manual_*220958` (fail), `*221209` (pass) |
| 3 | Open windows, focus, monitor arrangement preserved | **pass**: 65 top-level windows: placement, min/max state and z-order identical; foreground window unchanged throughout; topology unchanged | `acceptance_manual_*` "workspace preserved" |
| 4 | Correct imagery on all three monitors | **pass**: each monitor shows its own published source in the intended crop; statics differ from the live desktop by mean 2.2/255 (resampling only) | `manual_view.jpg`, `auto_view.jpg`, `*_quarter.png` |
| 5 | Image refresh while active | **pass**: a newly published MP4 swapped in 2.7 s after publication. The natural run also picked up the pipeline's own switch to the GOES-19 home segment | `acceptance_refresh_*222625`, `refresh_before/after.jpg` |
| 6 | Suppression during video and other exclusions | **pass (simulated)**: a held `ES_DISPLAY_REQUIRED` request (the signal browsers, players, meeting apps and slideshows raise) blocked activation at 63 s idle against a 30 s threshold; activation followed within one poll of release. Live probes on this desktop show no false positives (no fullscreen windows, `accepts_notifications`, exec state 0). Gate logic for every signal: 17 unit cases | `acceptance_suppress_*`, `test_ambient.py` |
| 7 | Sleep, resume, locking | **partial**: display **dim/off** validated naturally. Windows dimmed on its own schedule at 286 s idle while ambient was showing, and the host removed the view the same second, so ambient does not hold the display on. Lock/unlock and sleep/resume not exercised live (would need Cole's sign-in); code paths are WTS and power-broadcast notifications | `logs/ambient.log` 22:25:18 |
| 8 | Failure recovery | **pass**: hung viewer killed in 6.1 s, no surface left; viewer crash: surfaces gone in 10 ms, no orphaned ffmpeg; host killed while viewing: viewer + decoder gone in 10 ms; host restarts cleanly; missing imagery falls back through the published chain, and with nothing valid the last frame stays (unit) | `acceptance_failure_*222608`, `acceptance_refresh_*` |
| 9 | Resource consumption | **pass**: host at rest 0.03 % of one core, 16 MB private. While viewing (only then): viewer 2.1 % / 54 MB + ffmpeg 2.5 % / 172 MB (was 340 MB with ffmpeg's default threading; reduced). No network; GPU is GDI blits at 2 fps | `resources_*223021` |
| 10 | Manual activation, suspension, termination | **pass**: hotkey (0.39 s to visible), `ambient_ctl show/stop`, hotkey toggle-off without reopen. Suspension semantics (30 m, 1 h, until next login, resume) by unit test | `acceptance_manual_*`, `test_ambient.py` |
| – | Duplicate instances | **pass**: a second host exits on the session mutex; the task's repeat trigger does not start a second one | console, 22:26:51 |
| – | Shortened threshold restored | **done**: overrides reset; effective `idle_seconds` 300, `auto_enabled` true | `ambient_ctl status` |

## Defects found and fixed during validation
1. ffmpeg `-re` delayed the first frame 7.5 s at 2 fps → frames paced in the viewer.
2. Sub-pixel mouse jitter dismissed as a keystroke → raw mouse input while visible.
3. Hotkey ignored for 1.5 s after any key dismissal → narrowed to 0.6 s after a keyboard dismissal.
4. Killing a hung viewer killed only the venv launcher, which could have left the real viewer on screen → whole job
   terminated.
5. Heartbeat blocked the host loop up to 10 s → 1 s probes, kill after 4 s.
6. Log/status churn every poll while blocked → reasons compared with numbers normalised.
7. ffmpeg used 340 MB → 172 MB with single-threaded decode/filter.

## Not validated live
See [STATUS.md](STATUS.md#not-validated-live-and-why): lock/unlock, sleep/resume, monitor hot-plug and DPI change
while showing, real fullscreen video/games/slideshows/screen share, virtual-desktop switching.
