"""Record a user correction against a static asset.

Corrections are appended to config/feedback/static_corrections.jsonl and layered
over the asset record at read time. The machine finding is never overwritten.

  python scripts/assets/feedback.py <image> time_band evening --type wrong_band_boundary
  python scripts/assets/feedback.py <image> season winter
  python scripts/assets/feedback.py <image> environment coast,cliffs
  python scripts/assets/feedback.py --list
"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assets.asset_record import (
    append_correction, load_corrections, sha256,
    CORRECTIONS_PATH, CORRECTABLE_FIELDS, CORRECTION_TYPES,
    TIME_BANDS, SEASONS,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_ROOT = _REPO_ROOT / "static_backgrounds"
LIST_FIELDS = ("weather", "environment")

VALID = {"time_band": TIME_BANDS, "season": SEASONS}


def find_image(token):
    """Accept a path, a bare filename, or a sha256 prefix."""
    p = Path(token)
    if p.exists() and p.is_file():
        return p
    hits = [q for q in STATIC_ROOT.rglob(token) if q.is_file()]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise SystemExit("[FAIL] '" + token + "' matches " + str(len(hits)) + " files; give a path")
    if len(token) >= 8 and all(c in "0123456789abcdef" for c in token.lower()):
        for rec_path in STATIC_ROOT.rglob("*.asset.json"):
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            if ((rec.get("file") or {}).get("sha256") or "").startswith(token.lower()):
                return rec_path.with_name(rec_path.name[:-len(".asset.json")])
    raise SystemExit("[FAIL] no image matches '" + token + "'")


def do_list(limit):
    if not CORRECTIONS_PATH.exists():
        print("no corrections recorded yet")
        return
    lines = [l for l in CORRECTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(str(len(lines)) + " corrections recorded; showing last " + str(min(limit, len(lines))))
    for line in lines[-limit:]:
        r = json.loads(line)
        prev = r.get("previous")
        print("  " + r["recorded_at"][:16] + "  " + r["field"].ljust(12) +
              str(prev).ljust(14) + " -> " + str(r["corrected"]).ljust(14) +
              (r.get("correction_type") or "").ljust(22) + Path(r["path"]).name[:40])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?", help="path, filename, or sha256 prefix")
    ap.add_argument("field", nargs="?", choices=CORRECTABLE_FIELDS)
    ap.add_argument("value", nargs="?", help="new value; comma-separated for weather/environment")
    ap.add_argument("--type", dest="ctype", choices=CORRECTION_TYPES,
                    help="required for time_band: is the time estimate wrong, or the band boundary?")
    ap.add_argument("--note")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args()

    if args.list:
        do_list(args.limit)
        return

    if not (args.image and args.field and args.value is not None):
        ap.error("image, field and value are all required (or use --list)")

    if args.field == "time_band" and not args.ctype:
        ap.error("time_band corrections need --type: "
                 "wrong_time_estimate (the image is not that time of day) or "
                 "wrong_band_boundary (the time looks right, the label is the problem)")

    img = find_image(args.image)
    rec_path = img.with_name(img.name + ".asset.json")
    if not rec_path.exists():
        raise SystemExit("[FAIL] no asset record beside " + img.name)
    rec = json.loads(rec_path.read_text(encoding="utf-8"))

    value = [v.strip() for v in args.value.split(",")] if args.field in LIST_FIELDS else args.value
    if args.field in VALID and value not in VALID[args.field]:
        raise SystemExit("[FAIL] " + args.field + " must be one of " + str(list(VALID[args.field])))

    cur = ((rec.get("visual") or {}).get(args.field) or {})
    sha = (rec.get("file") or {}).get("sha256") or sha256(img)

    entry = append_correction(
        sha256=sha,
        rel_path=str(img.relative_to(_REPO_ROOT)).replace("\\", "/"),
        field=args.field,
        previous=cur.get("value"),
        previous_method=cur.get("method"),
        corrected=value,
        correction_type=args.ctype,
        note=args.note,
    )
    print("[ OK ] " + img.name)
    print("       " + args.field + ": " + str(entry["previous"]) +
          " (" + str(entry["previous_method"]) + ")  ->  " + str(value) + " (user)")
    if args.ctype:
        print("       type: " + args.ctype)
    print("       " + str(len(load_corrections())) + " corrections now in effect")


if __name__ == "__main__":
    main()
