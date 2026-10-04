#!/usr/bin/env python3
"""Storage janitor: retention for fetched satellite sequences.

Config (config/runtime_config.json -> storage):
  max_total_gb            hard ceiling for everything under paths.sequences_root
  max_age_days            sequences older than this are deletable
  min_sequences_per_view  never reduce any view below this count
  protected_paths         extra paths (relative to sequences_root) never touched

'staging' directories are always protected. Dry-run by default; --apply deletes.
Run:  python scripts/maintenance/storage_janitor.py [--apply]
"""
import argparse, json, re, shutil, sys
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")


def dir_size(p: Path) -> int:
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="actually delete (default: dry-run)")
    args = ap.parse_args()

    cfg = json.loads((REPO_ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
    storage = cfg.get("storage", {})
    _sr = cfg.get("paths", {}).get("sequences_root", "")
    seq_root = (REPO_ROOT / _sr) if _sr else Path("")
    if not str(seq_root) or not seq_root.exists():
        print(f"[FAIL] paths.sequences_root not found: {seq_root}")
        return 1

    ceiling = float(storage.get("max_total_gb", 40)) * 1024 ** 3
    max_age = int(storage.get("max_age_days", 14))
    min_keep = int(storage.get("min_sequences_per_view", 3))
    protected = {(seq_root / p).resolve() for p in storage.get("protected_paths", [])}
    cutoff = datetime.now() - timedelta(days=max_age)

    seqs = []
    for view_dir in sorted(d for d in seq_root.iterdir() if d.is_dir()):
        for ts_dir in sorted(d for d in view_dir.iterdir() if d.is_dir()):
            if ts_dir.name == "staging" or ts_dir.resolve() in protected:
                continue
            if not TS_RE.match(ts_dir.name):
                print(f"[SKIP] unrecognized dir, left alone: {ts_dir}")
                continue
            ts = datetime.strptime(ts_dir.name, "%Y-%m-%d_%H-%M-%S")
            seqs.append({"view": view_dir.name, "path": ts_dir, "ts": ts, "size": dir_size(ts_dir)})

    total = sum(s["size"] for s in seqs)
    per_view = {}
    for s in seqs:
        per_view.setdefault(s["view"], []).append(s)
    for lst in per_view.values():
        lst.sort(key=lambda s: s["ts"])

    print(f"[INFO] {len(seqs)} sequences, {len(per_view)} views, {total / 1024**3:.2f} GB on disk")
    print(f"[INFO] policy: ceiling {ceiling / 1024**3:.0f} GB, age {max_age}d, min {min_keep}/view")
    for view, lst in sorted(per_view.items()):
        print(f"  {view}: {len(lst)} seqs, {sum(s['size'] for s in lst) / 1024**3:.2f} GB")

    doomed = []

    def kept(view):
        return [s for s in per_view[view] if s not in doomed]

    for view, lst in per_view.items():
        for s in lst:
            if s["ts"] < cutoff and len(kept(view)) > min_keep:
                doomed.append(s)
    age_n = len(doomed)

    def remaining():
        return total - sum(s["size"] for s in doomed)

    if remaining() > ceiling:
        for s in sorted((x for x in seqs if x not in doomed), key=lambda x: x["ts"]):
            if remaining() <= ceiling:
                break
            if len(kept(s["view"])) > min_keep:
                doomed.append(s)

    freed = sum(s["size"] for s in doomed)
    print(f"\n[PLAN] delete {len(doomed)} sequences ({age_n} by age, {len(doomed) - age_n} by ceiling), "
          f"freeing {freed / 1024**3:.2f} GB -> {remaining() / 1024**3:.2f} GB retained")
    for s in sorted(doomed, key=lambda x: (x["view"], x["ts"])):
        print(f"  DEL {s['view']}/{s['path'].name}  {s['size'] / 1024**2:.0f} MB")

    if not doomed:
        print("[DONE] nothing to do")
        return 0

    if not args.apply:
        print("\n[DRY-RUN] no files touched. Re-run with --apply to execute.")
        return 0

    log_dir = REPO_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log = log_dir / f"janitor_{datetime.now():%Y%m%d_%H%M%S}.txt"
    ok = fail = 0
    lines = []
    for s in doomed:
        try:
            shutil.rmtree(s["path"])
            ok += 1
            lines.append(f"DELETED {s['path']}  {s['size']} bytes")
        except Exception as e:
            fail += 1
            lines.append(f"FAILED  {s['path']}  {e}")
            print(f"[ERROR] {s['path']}: {e}")
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[DONE] deleted {ok}, failed {fail}. Log: {log}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
