#!/usr/bin/env python3
"""Build an ObservationRecord from an existing fetched sequence's manifest.json.
Proves the timestamp contract against real frames. Usage:
  python scripts/planner/observation_from_manifest.py <view_key> [timestamp_dir]   (default: newest)
"""
import json, re, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CFG = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
CAT = json.loads((ROOT / "config" / "rammb_catalog.json").read_text(encoding="utf-8"))
SEQ = Path(CFG["paths"]["sequences_root"])

def frame_time(name):
    m = re.search(r"(\d{4})(\d{2})(\d{2})[T_-]?(\d{2})(\d{2})(\d{2})", name)
    if not m: return None
    y, mo, d, h, mi, s = map(int, m.groups())
    return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).isoformat()

def resolve(view_key):
    """Map a view_key back to catalog coordinates using the repo's own canonicalize()."""
    import sys as _s
    if str(ROOT) not in _s.path: _s.path.insert(0, str(ROOT))
    from config.config_loader import canonicalize
    for sk, sat in CAT["satellites"].items():
        for seck, sec in sat["sectors"].items():
            for pk, p in sat["products"].items():
                if canonicalize(f"{sat['title']}_{sec['title']}_{p['title']}") == view_key:
                    return sk, seck, pk
    return None, None, None

def main():
    view_key = sys.argv[1]
    vdir = SEQ / view_key
    ts = sys.argv[2] if len(sys.argv) > 2 else sorted(d.name for d in vdir.iterdir() if d.is_dir() and d.name != "staging")[-1]
    man = json.loads((vdir / ts / "manifest.json").read_text(encoding="utf-8"))
    times = [t for t in (frame_time(f["original"]) for f in man["frames"]) if t]
    sat, sec, prod = resolve(view_key)
    fp = CAT["satellites"][sat]["sectors"][sec]["footprint"] if sat else {"type": "unknown"}
    fam = CAT["satellites"][sat]["products"][prod]["family"] if sat else ""
    rec = {
        "observation_id": f"{sat}.{sec}.{prod}.{times[0] if times else ts}",
        "view_key": view_key, "satellite": sat, "sector": sec, "product": prod, "product_family": fam,
        "catalog_revision": CAT["fetched_at"],
        "acquired": {"start_utc": times[0] if times else None, "end_utc": times[-1] if times else None,
                     "frame_times_utc": times,
                     "cadence_min": CAT["satellites"][sat]["sectors"][sec]["cadence_min"] if sat else None},
        "fetched_at_utc": datetime.strptime(ts, "%Y-%m-%d_%H-%M-%S").astimezone(timezone.utc).isoformat(),
        "footprint": fp, "focus": fp,
    }
    out = vdir / ts / "observation.json"
    out.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(f"[ OK ] {out}")
    print(f"       resolved -> {sat}/{sec}/{prod} ({fam}); frames={len(times)} "
          f"acquired {rec['acquired']['start_utc']} .. {rec['acquired']['end_utc']}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
