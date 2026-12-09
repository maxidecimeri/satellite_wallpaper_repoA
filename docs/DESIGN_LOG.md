# Design log

Improvements identified but not yet built, newest first. An entry stays here
until it is either implemented or deliberately dropped, with the reason.

## 2026-12-08

### Re-geocode the static corpus from its filenames
Partly done, 2026-12-08, by scripts/metadata/regeocode_from_titles.py.
Verification-grade fixes went from 678 to 882 of 2,367. The pass also
corrected outright errors, not just precision: an Arlington, Virginia
photograph had been placed in Washington State, because the earlier pass
matched "Washington" out of "Washington, D.C."; a Cabo San Lucas photograph
sat in California, matched out of "Baja California".

It is deliberately conservative. A first attempt matched "cliffs and green
valley" to a town called Green in Ohio and a New Hampshire railway to Conway,
Arkansas, so only whole comma-components count, never a word lifted from a
phrase, and a US state in the title must agree with the city's admin1. That
cost 248 plausible-looking matches and was worth it.

What is left: 1,184 with no city match, 135 whose country the gazetteer does
not resolve, 138 with too few title components. The gazetteer is
geonames-cities15000, which has no landmark layer, so "Kalalau Valley" and
"Bora Bora" still cannot be resolved; those need a finer gazetteer, which
this environment cannot reach from the network. Running the script again is
a no-op, so it is safe to re-run after any gazetteer change.

### Compose the portrait canvas in PIL, not ffmpeg
make_mp4 scales the 1280x720 frame into a 1080x1920 portrait canvas with
ffmpeg padding, so the disk occupies 1080x607 and the bands above and below
it are empty black. Two consequences: the frame legend is scaled to 84% and
reads small on the panel, and the largest empty area on the display is
unreachable by anything that draws at frame level.

Padding in PIL before encoding would let the legend sit in those bands at
full size, which is where it visually belongs on a portrait screen. The
change touches a working renderer, so it wants its own pass with a rendered
comparison rather than being folded into other work.

### Stored granularity is noisy in both directions
Spotted in production. The Ozarks photograph of Eminence, Missouri carries
37.15N 91.36W, which is the town itself, while its record calls that a state
centroid; Missouri's actual centroid is near 38.46N 92.29W. So some fixes are
better than they claim to be, and the label understates them.

Under-claiming is the safe direction and nothing misleads, so this is not
urgent. It does mean the re-geocoding pass above should re-derive granularity
from the match it actually makes rather than trusting the stored value.

### Event-aware labels on planner program videos
`wallpapers/live_focus.json` already holds what the frame label lacks: a focus
point (`lat`, `lon`, `radius_km`), a caption headline such as "Tropical
Cyclone Bertrand", a `why_now`, a `claim_level` and source URLs. The frame
label is burned at fetch time, before the planner has chosen anything, so it
can only state the sector footprint. A Meteosat full disk therefore prints the
sub-satellite point while the thing the wallpaper is actually about sits at
6.5S 81.2E and has a name.

Program videos are assembled later, when the proposal is in hand. Labelling
there would let the wallpaper say what it is showing and why, which is the
educational payload. Keep `claim_level` visible so a reported event is not
displayed as a confirmed one.

### ScreenPad virtual-sector renderer
The Duo's ScreenPad is roughly 3.5:1. A full disk letterboxes badly. A virtual
sector cropped from the disk to that aspect would suit it. Until then
`surfaces.local.json` leaves the ScreenPad a static surface.

### Portrait renderer for phone backgrounds
Same canvas work as the ScreenPad, different aspect.

### Normalize line endings
The working tree mixes CRLF and LF with no `.gitattributes`. 90 files report
as modified when git runs from a Linux shell while reporting clean on Windows,
because `core.autocrlf` differs between them. A `* text=auto` attributes file
plus one renormalizing commit would end it. Deliberately not done as a side
effect of unrelated work: it touches most of the repository and deserves its
own commit.

### Coordinates on satellite frames sit top-right, not bottom-right
The preferred placement was bottom-right, which the CIRA/NOAA badge strip
already occupies at a fixed anchor. Top-right was taken instead. Revisit only
if the badge anchor is ever reconsidered; the badges are attribution and
should not simply be moved.

### Confidence is carried but not shown
`asset_record.GRANULARITY_CONFIDENCE` scores each granularity (landmark 0.9
down to country 0.15). Labels currently show the radius alone. If a later pass
produces mixed-quality fixes at the same granularity, showing confidence may
become worth the extra line.
