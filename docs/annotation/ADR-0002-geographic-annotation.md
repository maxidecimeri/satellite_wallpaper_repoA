# ADR-0002: Geographic annotation of wallpapers

Status: accepted, 2026-12-08

## Context

The wallpapers carried no indication of what they showed or where. A satellite
frame displayed a globe with a UTC stamp and attribution badges; a desktop
background displayed a photograph with nothing at all. The stated goal is to
glance at a monitor and understand what is on it, which also makes the system
something to learn from rather than only to look at.

Two imagery paths needed labelling, and they differ in what they can honestly
claim.

## Decision

A shared renderer, `scripts/render/annotate.py`, draws corner chips of text.
It only draws. What a label may claim is decided by each caller from its own
metadata.

**Satellite frames** (`scripts/fetch/frame_label.py`, burned in by
`tile_fetcher`): view name top-left, coordinates top-right, in the black
margin beside the disk. Coordinates come from the sector footprint in
`rammb_catalog.json`, the same entry that resolved the view and selected the
tiles, so the label cannot drift from the imagery. Three footprint shapes are
handled: a disk states its sub-satellite point, a bbox states its bounds, a
roaming mesoscale sector states that its position varies. A sector the catalog
does not pin down, such as the JPSS hemispheres, gets no coordinates and logs
a warning.

**Static backgrounds** (`scripts/assets/static_label.py`, applied by
`wallpaper_manager`): place name top-left, coordinates bottom-right. Both come
from the image's schema v2 asset record and its original filename.

## The precision problem

Most of the static corpus is geocoded only to a centroid. Printing those
coordinates bare would defeat the only job the label has, which is letting you
check the picture against where it claims to be. The Kalalau Valley photograph
is on Kauai and carries Hawaii's state centroid, which is on Maui.

So a coordinate is never printed alone. It is printed with the granularity and
radius the record itself claims, "state centroid 300 km", using the same
`GRANULARITY_RADIUS_KM` that `filter_by_footprint` already trusts when it
treats a coarse fix as a disc rather than a point. A fix of unknown precision
is omitted rather than dressed up. Nothing is geocoded at label time.

## Consequences

- Originals are never modified. Labelled copies go to `wallpapers/labeled/`,
  which is ignored, and those are what get set as wallpaper.
- Switchable through `annotate_statics` in `runtime_config.json`.
- Two chip styles: a white plate on the black satellite canvas, matching the
  UTC stamp already drawn there, and a translucent dark plate over
  photographs.
- What was drawn is recorded under `label` in the frame manifest.
- Titles restore punctuation that the source filenames flattened, where it is
  unambiguous: HTML entities and abbreviations such as `St__Lawrence`.
- The honest labelling makes the weakness of the geocoding visible on screen.
  Improving it is tracked in `docs/DESIGN_LOG.md` and is the single highest
  value follow-up.
