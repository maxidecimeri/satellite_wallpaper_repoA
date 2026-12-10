# ADR-0001: Ambient viewing layer for the C3 workstation

Status: accepted (implemented 2026-11-27, branch `feature/intelligent-wallpaper-system`)
Scope: C3 (three monitors). Zenbook Duo and iPhone: see [CROSS_DEVICE.md](CROSS_DEVICE.md).

## Context

The wallpaper pipeline already publishes everything on the desktop layer: Wallpaper Engine plays the program MP4 on the
portrait satellite surface (screen-3, `\\.\DISPLAY3`, 1080x1920, WE `Monitor2`), and the statics task sets a
time-of-day photo on each landscape screen through `IDesktopWallpaper` (fill). Open applications normally hide all of
it. The commission asks for that imagery to be visible during inactivity and on demand, without disturbing the
workspace, and treats a wrong activation as worse than a missed one.

Machine facts that shaped the decision (read 2026-11-27, not changed):

| Fact | Value | Consequence |
|---|---|---|
| Monitors | DISPLAY1 1920x1080 @ (0,0) primary, DISPLAY2 1920x1080 @ (1920,0), DISPLAY3 1080x1920 @ (3840,0), all 96 DPI | three surfaces, mixed orientation, non-rectangular virtual screen |
| Desktop tree (Win 11 25H2) | `Progman` > `SHELLDLL_DefView` (icons) and `WorkerW` > `WPEVideoWallpaper` (WE) | the wallpaper layer is a child of Progman alongside the icons |
| Display off (AC) | 300 s; dims about 15 s earlier | equal to the requested 5-minute idle default (see Decision D-1) |
| Screensaver | none configured | no existing screensaver to coexist with or replace |
| `ForegroundLockTimeout` | 2147483647 (focus stealing disabled) | no background process can take focus; an activating surface is impossible for automatic mode |

## Options evaluated

### 1. Native Windows desktop reveal
Show Desktop (Win+D / `IShellDispatch.ToggleDesktop`), Aero Peek, or minimising windows.
- Win+D and minimising change window state: restore order, maximised/snapped state and focus are reconstructed by
  the shell afterwards, imperfectly (snap groups, tool windows and some apps do not return as they were).
- Aero Peek is a transient hover state with no supported API to hold it.
- Reveals only the bare desktop, icons included.
**Rejected:** manipulates other applications, which the commission rules out.

### 2. Dedicated borderless, non-activating display surfaces (chosen)
One topmost `WS_POPUP` window per monitor with `WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST`, painting the
pipeline's published imagery. No other window is touched; focus never moves.
Two sub-variants were prototyped:
- **2a: DWM thumbnail of the desktop layer** (`DwmRegisterThumbnail` of `Progman` into each surface). Zero decode cost
  and pixel-exact, and it worked (prototype run 2026-11-27 22:00; focus unchanged), but `Progman` also contains the icon
  view, so desktop icons appear over the imagery, and the result depends on undocumented shell window structure.
- **2b: render the published outputs directly (chosen).** The portrait surface plays the MP4 that WE's own config says
  is on `Monitor2`. The landscape surfaces draw the file `IDesktopWallpaper::GetWallpaper` reports for that monitor,
  with the desktop's fit mode. Measured fidelity against the real desktop: mean absolute difference 2.2/255 on the
  statics (resampler difference only; identical crop).

### 3. Custom screensaver (.scr)
- Pros: Windows owns the idle timer and already withholds the screensaver while an application holds a display power
  request, so suppression would come largely for free.
- Cons: enabling it rewrites the user's `ScreenSaveActive/TimeOut/SCRNSAVE.EXE` (HKCU desktop settings). Windows
  starts it with its own semantics: it takes focus, swallows input, can require sign-in on resume, and does not run at
  all while any display request is held. No per-session suspend, and no hotkey without a second process. It also
  cannot keep the overlay up across the pipeline's MP4 switches without the same rendering code as option 2.
**Rejected as primary.** Its one real advantage, honouring display power requests, is reproduced in option 2 by
reading the aggregate execution state (`CallNtPowerInformation(SystemExecutionState)`), which needs no elevation and
was verified live (`0x2` while another process held `ES_DISPLAY_REQUIRED`, `0x0` otherwise).

## Decision

Option 2b. Two processes:

- **host** (`scripts/ambient/host.py`): one per logon (session mutex `Local\SatWallpaperAmbientHost`), hidden
  top-level message window. It owns the global hotkey (`RegisterHotKey`), polls `GetLastInputInfo` every 2 s (one
  cheap call), and runs the suppression probes only once the idle threshold is reached. It handles session
  lock/unlock (`WTSRegisterSessionNotification`), display on/dim/off (`GUID_CONSOLE_DISPLAY_STATE`) and
  suspend/resume (`WM_POWERBROADCAST`). It starts and supervises the viewer.
- **viewer** (`scripts/ambient/viewer.py`): the surfaces. It exists only while ambient is on screen, so nothing is
  decoded or held in memory otherwise. Its ffmpeg decoder runs in a kill-on-close job; the viewer itself runs in the
  host's kill-on-close job.

### Input policy (commission §4, §5)
- **Idle:** `GetLastInputInfo` only. No hooks, and no input registration of any kind while ambient is not showing.
- **Dismissal while showing:** pointer messages reach the surfaces directly, because they cover every monitor; a move
  beyond 12 px, any button, or the wheel dismisses. Keystrokes never reach a non-activating window, so a key is
  inferred: the input clock advanced and no mouse event did.
- **Raw mouse input, while visible only.** The viewer registers for raw *mouse* input (`RegisterRawInputDevices`,
  usage page 1 / usage 2, `RIDEV_INPUTSINK`; never the keyboard) for the life of the viewer process. Without it,
  sub-pixel mouse noise (input with no cursor movement) is indistinguishable from a keystroke and dismissed the view in
  testing. Only a count and a summed motion vector are kept, and both are discarded on exit.
- **Focus:** never taken. Consequence: **the keystroke that dismisses ambient also reaches the focused application**
  (the surfaces cannot consume it without either taking focus, which `ForegroundLockTimeout` forbids here and the
  commission discourages, or a keyboard hook, which the commission forbids). Mouse dismissal is fully absorbed, and
  the hotkey is consumed by `RegisterHotKey`. Documented in OPERATIONS.md.

### Imagery contract (consumes published outputs only)
Order for the satellite surface (from `config/surfaces.json`): WE config `selectedwallpapers.Monitor<we_monitor>.file`
→ `wallpapers/live_focus.json` `mp4` → the production pointer. The first that exists on disk wins. Other monitors:
`IDesktopWallpaper::GetWallpaper` + `GetPosition`. Re-resolved every 5 s while showing; a changed file is decoded in
the background and swapped in on its first frame. An unreadable or missing file leaves the previous imagery up.
Frames are paced in the viewer at the stream's own rate (2 fps). ffmpeg's `-re` was rejected because it withholds
output for about 7.5 s at 2 fps.

### Suppression (automatic activation only; any one blocks)
| Signal | Source | Covers |
|---|---|---|
| auto disabled / suspended | operator state | operator control |
| session locked, console/remote connect changes | WTS notifications | lock, fast user switching |
| display off or dimmed | `GUID_CONSOLE_DISPLAY_STATE` | display-off transitions; never activates into or holds a dark/dimmed screen |
| < threshold since host start, resume, unlock or display-on | host clock | sleep/resume, sign-in |
| Windows notification state ≠ accepts_notifications | `SHQueryUserNotificationState` | exclusive and borderless fullscreen apps (busy, D3D fullscreen), presentation mode, quiet time, not present |
| display power request held | `CallNtPowerInformation(SystemExecutionState)` & `ES_DISPLAY_REQUIRED` | video in browsers/players (including windowed), most meeting apps during calls, slideshows |
| a visible window covers a whole monitor | `EnumWindows` + monitor rects (cloaked, shell and own windows excluded) | fullscreen video/games on *any* monitor, not only the foreground one |
| screensaver running | `SPI_GETSCREENSAVERRUNNING` | coexistence |
| RDP session or RDS shadowing | `SM_REMOTESESSION`, `SM_REMOTECONTROL` | Remote Desktop |
| listed process running | `config/runtime_config.json` `ambient.suppress_processes` (default `cpthost.exe` Zoom share, `quickassist.exe`, `remoting_desktop.exe` Chrome Remote Desktop session) | screen sharing / remote control where a session-scoped process exists |
| any probe unreadable | | treated as "cannot tell" = block |

Power settings are never read for writing, `SetThreadExecutionState` is never called, and the surfaces do not count as
input, so Windows dims and turns off the monitors on its own schedule (verified, VALIDATION.md).

## Consequences and known limits
- Third-party remote-control tools whose session process is always running (TeamViewer, AnyDesk, RustDesk) cannot be
  told apart from "installed but idle". An active controller generates input, which resets idle anyway, but a
  view-only observer is not detected. Add their session process to `suppress_processes` if needed.
- Screen sharing in browser-based meetings (Meet, Teams web) is detected only through the display request the
  browser holds during the call. Windows exposes no API that reports "this screen is being captured".
- A fullscreen app that holds no display request and that Windows does not classify as busy, *and* that does not cover
  a whole monitor rectangle, is not detected. No such case was found on C3.
- The dismissing keystroke reaches the focused application (above).
- The 2a/2b trade means the overlay shows what the pipeline published, not literally the desktop. If WE were showing
  something other than what its config says (WE crashed or paused), the overlay shows the configured file.

## Rollback
The layer is additive: no pipeline file, task or setting was changed apart from a new `ambient` block in
`config/runtime_config.json` and one new line in `tools/install_tasks.bat`. `tools/uninstall_ambient.ps1` removes the
task, processes and state; `git revert` of the ambient commits removes the code.
