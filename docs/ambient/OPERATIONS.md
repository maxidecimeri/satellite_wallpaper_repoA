# Ambient viewing: configuration and operations

The ambient layer shows the satellite wallpaper (and the statics beside it) over open windows: automatically after a
period of genuine inactivity, or on demand with a hotkey. It never moves, minimises or focuses another window, and it
disappears on the first deliberate mouse or keyboard input. Design: [ADR-0001](ADR-0001-ambient-viewing-layer.md).

## Everyday use

| Want | Do |
|---|---|
| Look at it now | **Ctrl+Alt+Shift+F12** |
| Put it away | move the mouse, click, scroll, press any key, or the hotkey again |
| Not now (meeting, film, demo) | `ambient_ctl suspend 30m` · `suspend 1h` · `suspend login` (until the next sign-in) |
| Back on | `ambient_ctl resume` |
| Stop the viewer this instant | `ambient_ctl stop` (the host keeps running) |
| Stop everything until next sign-in | `ambient_ctl quit` (restart early: `ambient_ctl start`) |

The key you press to dismiss ambient also reaches whatever application had focus, because ambient never takes focus.
Move the mouse, or use the hotkey, to dismiss without typing into anything. The hotkey itself is consumed.

`ambient_ctl` is `scripts\ambient\ambient_ctl.py`. Run it with the project venv from the repo root:

```powershell
G:\GitHub\satellite_wallpaper_repoA\satellite_wallpaperA\Scripts\python.exe G:\GitHub\satellite_wallpaper_repoA\scripts\ambient\ambient_ctl.py status
```

## Settings

Defaults live in `config/runtime_config.json` under `ambient` (tracked). Operator changes made with `ambient_ctl` go
to `config/ambient_state.json` (untracked, per machine) and take effect immediately. `ambient_ctl reset` drops them.

| Setting | Default | ctl | Meaning |
|---|---|---|---|
| `auto_enabled` | true | `auto on\|off` | automatic activation |
| `idle_seconds` | 300 | `idle <s>` | inactivity before automatic activation (10 to 86400) |
| `hotkey_candidates` | ctrl+alt+shift+f12, f11, f10 | `hotkey <spec>\|default` | the first that no other program holds is registered; a pinned `hotkey` is used alone |
| `move_threshold_px` | 12 | | pointer travel that counts as intentional (smaller is treated as jitter) |
| `arm_quiet_ms` | 400 | | after appearing, wait for input to settle before arming dismissal |
| `suppress_on_display_required` | true | | block while any app holds the display on (video, calls, slideshows) |
| `suppress_on_fullscreen_window` | true | | block while any visible window covers a whole monitor |
| `suppress_processes` | cpthost.exe, quickassist.exe, remoting_desktop.exe | | block while any of these runs (Zoom screen share, Quick Assist, Chrome Remote Desktop session) |
| `poll_seconds` | 2 | | host idle check interval |
| `imagery_check_seconds` | 5 | | while showing, how often to look for newly published imagery |
| `viewer_heartbeat_timeout_s` | 4 | | an unresponsive viewer is killed after this long |
| `max_view_seconds` | (unset) | | optional cap on a single showing |

Hotkey spec: modifiers `ctrl`, `alt`, `shift`, `win` joined with `+`, then a letter, digit, `f1`–`f24`, `pause` or
`scrolllock`. Conflicts are checked when the hotkey is registered: a combination another program has registered fails
and the next candidate is tried (`status` shows `hotkey_conflicts`). Shortcuts an application handles only inside its
own window cannot be detected by any Windows API. The F10–F12 triple-modifier defaults were chosen because they are
unused by Windows, Office, browsers and VS Code.

**Display timeout matters.** Ambient can only appear if the idle threshold is shorter than the Windows
"turn off display" timeout. On C3 that timeout is 5 minutes, and Windows dims about 15 s before it. With the 5-minute
default, the monitors go dark before ambient would start. The host logs a warning and `status` shows
`display_off_timeout_s`. Either lengthen the display timeout (Settings › System › Power › Screen and sleep) or lower
`idle_seconds`. Ambient never changes power settings.

## What blocks automatic activation

`ambient_ctl status` lists the current `blockers`; `logs\ambient.log` records each change of reason. Any one of:
auto off · suspended · session locked · display off or dimmed · less than the threshold since host start, resume,
unlock or display-on · Windows reports fullscreen, D3D fullscreen, presentation mode, quiet time or not present · an
application holds the display on · a window covers a whole monitor · screensaver running · Remote Desktop session or
shadowing · a listed sharing/remote-control process · any of these signals unreadable. Manual activation ignores
these except a locked session.

## Lifecycle

| | |
|---|---|
| Install | `powershell -ExecutionPolicy Bypass -File tools\install_ambient.ps1` (also run by `tools\install_tasks.bat`). Registers **SatWallpaper Ambient** for the current user, non-elevated: at logon, plus a 15-minute repeat that restarts a dead host (a live host makes it a no-op). No time limit. |
| Uninstall | `powershell -ExecutionPolicy Bypass -File tools\uninstall_ambient.ps1` (`-KeepState` keeps overrides). Removes the task, stops the processes, deletes the runtime state. The pipeline is not touched. |
| Rollback | uninstall, then `git revert` the ambient commits. The only shared-file edits are the `ambient` block in `config/runtime_config.json` and one line in `tools/install_tasks.bat`. |
| One instance | session mutex `Local\SatWallpaperAmbientHost`; a second start exits immediately |
| Logs | `logs\ambient.log` (host and viewer lines tagged), `logs\ambient_status.json` (live status) |
| Process tree | conhost → cmd → python host → (while showing) python viewer → ffmpeg. Viewer and decoder are in kill-on-close jobs, so killing the host or the viewer takes everything below with it. |

## Failure behaviour

| Failure | Behaviour |
|---|---|
| No new imagery / file missing / undecodable | keeps showing the last valid frame; logs it |
| WE config missing or not naming a file | falls back to `wallpapers/live_focus.json`, then the production pointer |
| Viewer crashes | its surfaces vanish with it; host logs a viewing-layer failure and pauses automatic activation 1 min, then 5 min, then 30 min on repeats |
| Viewer hangs | host probes it every poll (1 s timeout) and kills the whole tree after 4 s unresponsive |
| Host dies | the job closes: viewer and ffmpeg die with it, so no surface can be left behind. The 15-minute task repeat restarts the host |
| Monitor added/removed, resolution or DPI change while showing | surfaces are rebuilt for the new topology |
| Lock, sleep, display off or dim while showing | viewer is stopped immediately |
| Pipeline failures | invisible here except as "imagery not updating"; the layer never fetches or renders |

## Testing

```powershell
G:\GitHub\satellite_wallpaper_repoA\satellite_wallpaperA\Scripts\python.exe -m unittest scripts.ambient.tests.test_ambient
```

Live acceptance (drives synthetic input; host must be running): `scripts\ambient\tests\acceptance.py manual`,
`auto 30`, `suppress 30`, `failure`. Resources: `scripts\ambient\tests\measure.py 60`. After a shortened-threshold
test, restore the default with `ambient_ctl idle 300` or `ambient_ctl reset`.
