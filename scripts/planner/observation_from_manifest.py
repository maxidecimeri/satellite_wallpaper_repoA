#!/usr/bin/env python3
"""Build an ObservationRecord from a fetched sequence's manifest.json (acquisition times from frame filenames)."""
import json, re, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from config.config_loader import canonicalize
CFG = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
CAT = json.loads((ROOT / "config" / "rammb_catalog.json").read_text(encoding="utf-8"))
SEQ = ROOT / CFG["paths"]["sequences_root"]

def frame_time(name):
    m = re.search(r"(\d{4})(\d{2})(\d{2})[T_-]?(\d{2})(\d{2})(\d{2})", name)
    if not m: return None
    y, mo, d, h, mi, s = map(int, m.groups())
    return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).isoformat()

def resolve(view_key):
    for sk, sat in CAT["satellites"].items():
        for seck, sec in sat["sectors"].items():
            for pk, p in sat["products"].items():
                if canonicalize(f"{sat['title']}_{sec['title']}_{p['title']}") == view_key:
                    return sk, seck, pk
    return None, None, None

def newest_sequence(view_key, not_before_local=None):
    vdir = SEQ / view_key
    if not vdir.exists(): return None
    dirs = sorted(d.name for d in vdir.iterdir() if d.is_dir() and d.name != "staging" and (vdir / d.name / "manifest.json").exists())
    if not_before_local is not None:  # folder name = first frame UTC; fetched-when = manifest mtime
        dirs = [d for d in dirs if datetime.fromtimestamp((vdir / d / "manifest.json").stat().st_mtime) >= not_before_local]
    return dirs[-1] if dirs else None

def build_observation(view_key, ts):
    vdir = SEQ / view_key
    man = json.loads((vdir / ts / "manifest.json").read_text(encoding="utf-8"))
    times = [t for t in (frame_time(f["original"]) for f in man["frames"]) if t]
    sat, sec, prod = resolve(view_key)
    fp = CAT["satellites"][sat]["sectors"][sec]["footprint"] if sat else {"type": "unknown"}
    fam = CAT["satellites"][sat]["products"][prod]["family"] if sat else ""
    rec = {"observation_id": f"{sat}.{sec}.{prod}.{times[0] if times else ts}", "view_key": view_key,
           "satellite": sat, "sector": sec, "product": prod, "product_family": fam, "catalog_revision": CAT["fetched_at"],
           "acquired": {"start_utc": times[0] if times else None, "end_utc": times[-1] if times else None,
                        "frame_times_utc": times, "cadence_min": CAT["satellites"][sat]["sectors"][sec]["cadence_min"] if sat else None},
           "fetched_at_utc": datetime.strptime(ts, "%Y-%m-%d_%H-%M-%S").astimezone(timezone.utc).isoformat(),
           "footprint": fp, "focus": fp, "sequence_dir": str(vdir / ts)}
    (vdir / ts / "observation.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec

if __name__ == "__main__":
    vk = sys.argv[1]; ts = sys.argv[2] if len(sys.argv) > 2 else newest_sequence(vk)
    r = build_observation(vk, ts)
    print(f"[ OK ] {r['sequence_dir']}\\observation.json  ->  {r['satellite']}/{r['sector']}/{r['product']} frames={len(r['acquired']['frame_times_utc'])} {r['acquired']['start_utc']} .. {r['acquired']['end_utc']}")
