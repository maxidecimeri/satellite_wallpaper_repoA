# Ambient viewing: status and outstanding decisions

Updated 2026-11-27. Register item PRJ-06 (Satellite Wallpaper). Commission: Ambient Viewing Mode.

## Status

| Workstream | State |
|---|---|
| Architecture decision | done: [ADR-0001](ADR-0001-ambient-viewing-layer.md), non-activating overlay rendering the published outputs |
| Manual viewing (hotkey, ctl) | implemented and validated |
| Dismissal (pointer, keyboard, jitter tolerance) | implemented and validated |
| Automatic activation | implemented and validated at a 30 s test threshold; default restored to 300 s |
| Suppression | display requests, fullscreen windows, Windows busy states, lock, display dim/off, sleep/resume, RDP, listed processes; display-request path validated live, the rest validated by unit test and live probes ([VALIDATION](VALIDATION.md)) |
| Failure handling | viewer hang, viewer crash, host crash, missing imagery: validated live |
| Install / uninstall / rollback | scripts written; logon task installed on C3 |
| Cross-device | assessment only: [CROSS_DEVICE](CROSS_DEVICE.md) |

## Decisions for Cole

1. **Display timeout vs. idle threshold (blocks the feature in practice).** C3 turns its displays off after 5 minutes on
   AC and dims about 15 s before that. The commission's 5-minute idle default therefore never shows anything: the
   monitors go dark first. Ambient does not change power settings. Choose one:
   - **(a, recommended)** lengthen "turn my screen off after" to 15–30 minutes (Settings › System › Power). Ambient
     then runs from minute 5 until the displays sleep;
   - (b) keep the display timeout and lower the threshold, e.g. `ambient_ctl idle 150`, which gives about 2 minutes of
     viewing before the dim;
   - (c) leave both and use manual mode only.
2. **Dismissing keystroke reaches the focused app.** Inherent to never taking focus; the alternatives are a keyboard
   hook (ruled out by the commission) or stealing focus (blocked on this machine by `ForegroundLockTimeout`, and it
   would disturb apps). Accept as documented, or ask for focus-taking manual mode only (activate on hotkey, restore
   focus on exit), as a follow-up.
3. **Raw mouse input while visible.** Needed to tell mouse jitter from keystrokes (see ADR). Mouse only, only while
   ambient is on screen, nothing retained. Confirm this sits within the commission's "no hooks, no input capture"
   intent.
4. **Cross-device:** whether to add the device-neutral `published.json` manifest and still render to the pipeline (a
   prerequisite for both the Zenbook and the iPhone), and for the iPhone, which transport (link-shared file vs. iCloud
   Drive sync).

## Not validated live (and why)
- Workstation lock/unlock and sleep/resume while showing: would interrupt the unattended session (lock needs Cole's
  sign-in to clear). Code paths are the documented WTS / power broadcast notifications; the dim/off path was exercised
  naturally.
- Monitor hot-plug, resolution and DPI change while showing: changing display settings unattended was judged too
  intrusive. Rebuild path exists (`WM_DISPLAYCHANGE` / `WM_DPICHANGED`).
- Real fullscreen video, games, PowerPoint slideshow, Teams/Zoom share: simulated by the same signal those apps raise
  (display power request); the fullscreen-window and Windows busy-state probes were checked for false positives on
  the live desktop. Worth a 10-minute hands-on pass by Cole.
- Virtual desktop switching while showing: any switch shortcut is keyboard input and dismisses first.
