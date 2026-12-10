# Cross-device consumption of the published imagery (assessment, not implemented)

Separate from the C3 implementation by design: nothing here blocks or changes it. Facts marked *verify on device*
come from general platform knowledge and have not been checked on Cole's hardware.

## Principle: one pipeline, many presenters

The pipeline (plan → fetch → render) runs once, on C3. Each device is a *presenter* that reads published outputs and
owns its own composition, scheduling and platform rules. Today the published outputs are C3-shaped: WE's config names
the MP4, the canvas is 1080x1920, and the statics are per-monitor files that Windows' wallpaper object knows about. Other
devices therefore need one small pipeline-side addition, plus presenter code that lives outside the pipeline.

**Recommended pipeline addition (small, device-neutral):** after `display_tick` confirms a switch, write
`wallpapers/published.json`:

```json
{"at": "...", "proposal_id": "...", "view_key": "...", "caption": {...}, "focus": {...},
 "renders": {"portrait_1080x1920_mp4": "program/<view>.a.mp4",
             "still_png": "program/<view>.still.png"},
 "source_frames": "processed-images/<view>/<run>/"}
```

plus a single still (the last frame, at source resolution) next to the MP4. Device presenters crop from the still or the
source frames to their own geometry. The C3 ambient layer can switch to this manifest later with no change in
behaviour: it already resolves WE → live_focus → production pointer, and `published.json` would slot in first.

Transport off C3: a synced folder (the existing Google Drive for Desktop mount, or OneDrive) holding only
`published.json`, the still and a short MP4. That is a few MB per hour. No device fetches from CIRA/SLIDER itself.

## ASUS Zenbook Duo (dual 14" OLED, detachable keyboard)

Geometry (*verify on device* with `scripts/deploy/list_monitors.py`): two 16:10 OLED panels, 1920x1200 or 2880x1800
depending on SKU, typically at 150–200% scaling, stacked on a hinge. Postures change the topology:

| Posture | Topology | Composition that fits |
|---|---|---|
| Laptop (keyboard on lower screen) | one landscape panel | single landscape crop |
| Dual screen, stacked | two landscape panels → one tall ~16:20 canvas | a full disk fits almost perfectly; leave the hinge seam (a few mm of bezel) on dark space, not on a feature |
| Book (rotated) | two portrait panels side by side | two portrait panels: satellite + companion static, like C3's portrait/landscape pairing |
| Desktop (kickstand, keyboard off) | stacked or single | as stacked |

What carries over unchanged: `scripts/ambient` itself. The viewer enumerates whatever monitors exist, is per-monitor-DPI
aware, rebuilds on topology change (posture switches fire display-change messages), and the host's idle and
suppression logic is the same. What is device-specific:
- a Zenbook `config/surfaces.json` per posture, and an allocator layout `stacked_satellite` that spans both panels
  with a seam-aware crop. This belongs in `scripts/display/surfaces.py`, keyed by topology, not in the pipeline;
- the Duo has no Wallpaper Engine requirement. Its presenter reads `published.json` and the still/MP4;
- **battery:** add an `ac_only` ambient setting (default on for laptops). The 2 fps decode is light, but a lit OLED is
  not;
- **OLED care:** the satellite frames are mostly static black space with fixed logos and timestamps. Add a slow
  sub-pixel drift (a few px per minute) and keep `max_view_seconds` bounded. Windows' own display timeout still applies
  and is never overridden;
- the lower panel is a touch surface. A touch counts as "other input" and dismisses, which is the correct behaviour.

Effort once the manifest exists: roughly a day (surfaces/allocator layout, seam crop, `ac_only`, drift).

## iPhone

What iOS allows (*verify on device, current iOS*):
- Third-party apps cannot set the wallpaper. The supported route is the **Shortcuts "Set Wallpaper"** action, run from a
  **personal automation** (time of day, charger connected, Focus change, etc.). Recent iOS versions let time-of-day
  automations run without a confirmation prompt; older ones ask.
- Automations fire at chosen times, not on file change. Roughly hourly freshness means one automation per slot, or
  a few a day, which matches the program's hourly cadence closely enough.
- Video is not a wallpaper. Motion is limited to Live Photo lock screens. Treat the phone as **stills only**.
- There is no equivalent of the desktop ambient layer. The nearest native surface is **StandBy** (charging, landscape,
  locked), which can show a Photos widget fed from an album. Getting pipeline stills into a specific iCloud album
  automatically from Windows is not reliably supported. Flag this as an experiment, not a plan.

Composition:
- portrait, about 19.5:9 (e.g. 1179x2556 on current Pro models; *verify*); render from source frames, not by upscaling
  the C3 portrait canvas;
- keep the top ~28% (clock, Dynamic Island, widgets) and bottom ~8% (home indicator, flashlight/camera) free of the
  subject. The lock-screen depth effect needs a subject segmentation iOS decides on, so satellite imagery rarely gets it;
- the caption cannot ride along (no overlay text on wallpapers) unless burned into the still, and burned-in text
  collides with the clock. Recommend a clean still on the phone.

Pipeline-side need: a `phone_portrait` still render per program item (crop centred on `focus`, safe-area aware), written
next to `published.json` at a stable URL or synced path the Shortcut can fetch ("Get Contents of URL" → "Set
Wallpaper"). The fetch needs either a public-by-link file (privacy trade-off, since it reveals the current imagery
only) or iCloud Drive sync from C3. Decision for Cole before any build.

Effort: the still render is a few hours of pipeline work. The Shortcut is configuration on the phone, which Cole has
to build (it cannot be installed remotely).

## Not doing
- No iOS app. Platform rules make it no better than Shortcuts for wallpaper.
- No per-device fetching. Every device reads C3's published outputs.
