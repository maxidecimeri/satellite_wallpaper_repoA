#!/usr/bin/env python3
"""Turn the latest proposal into a PREPARED program: for each item, find the sequence fetched this cycle,
write its observation record, verify lesson groups are synchronized, render a program MP4 (separate dir).
Never touches production views_config or the production GeoColor MP4. Writes proposals/prepared/<id>.json + latest.json."""
import json, os, subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "planner")); sys.path.insert(0, str(ROOT))
from observation_from_manifest import build_observation, newest_sequence
sys.path.insert(0, str(ROOT / "scripts" / "render"))
from slots import CANVAS_VF, atomic_write, load_state, place, program_lock
CFG = json.loads((ROOT / "config" / "runtime_config.json").read_text(encoding="utf-8"))
OUT = ROOT / "wallpapers" / "program"; OUT.mkdir(parents=True, exist_ok=True)
PREP = ROOT / "proposals" / "prepared"; PREP.mkdir(parents=True, exist_ok=True)

def render(view_key, seq_dir, fps):
    staging = Path(seq_dir)
    frames = sorted(staging.glob("frame_*.png")) or sorted(staging.glob("*.png"))
    if not frames: return None, "no frames"
    pattern = str(staging / "frame_%03d.png") if (staging / "frame_000.png").exists() else None
    out = OUT / f"{view_key}.mp4"; tmp = OUT / f"{view_key}.tmp.mp4"
    if pattern:
        cmd = ["ffmpeg", "-y", "-framerate", str(fps), "-i", pattern]
    else:
        lst = OUT / f"{view_key}.frames.txt"
        lst.write_text("".join(f"file '{f.as_posix()}'\n" for f in frames), encoding="utf-8")
        cmd = ["ffmpeg", "-y", "-r", str(fps), "-f", "concat", "-safe", "0", "-i", str(lst)]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-vf", CANVAS_VF, "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0: return None, r.stderr[-300:]
    try: out = place(view_key, tmp, OUT, OUT / "display_state.json")
    except PermissionError: return None, "both slots locked by player"
    return out, None

def main():
    prop = json.loads((ROOT / "proposals" / "latest.json").read_text(encoding="utf-8"))
    cycle_start = datetime.fromisoformat(prop["generated_at_local"]).replace(tzinfo=None) - timedelta(minutes=5)
    fps_default = float(CFG.get("defaults", {}).get("fps", 2.0))
    prepared = []
    for it in prop["items"]:
        vk = it["observation_spec"]["view_key"]; rec = dict(it); rec["prepare"] = {}
        ts = newest_sequence(vk, not_before_local=cycle_start)
        if not ts:
            rec["status"] = "unavailable"; rec["prepare"]["reason"] = rec["prepare"]["cause"] = "no sequence fetched this cycle"; prepared.append(rec); continue
        obs = build_observation(vk, ts)
        if not obs["acquired"]["frame_times_utc"]:
            rec["status"] = "unavailable"; rec["prepare"]["reason"] = rec["prepare"]["cause"] = "frame timestamps unparseable"; prepared.append(rec); continue
        fps = float(CFG.get("views", {}).get(it["observation_spec"]["product"], {}).get("fps", fps_default))
        mp4, err = render(vk, obs["sequence_dir"], fps)
        if not mp4:
            rec["status"] = "unavailable"; rec["prepare"]["reason"] = rec["prepare"]["cause"] = f"render failed: {err}"; prepared.append(rec); continue
        rec["status"] = "prepared"
        rec["prepare"] = {"sequence_dir": obs["sequence_dir"], "observation": str(Path(obs["sequence_dir"]) / "observation.json"),
                          "acquired_start_utc": obs["acquired"]["start_utc"], "acquired_end_utc": obs["acquired"]["end_utc"],
                          "frames": len(obs["acquired"]["frame_times_utc"]), "mp4": str(mp4), "fps": fps}
        prepared.append(rec)

    # group synchronization: every member prepared, acquisition intervals overlap >= 80% of the shortest window
    groups = {}
    for r in prepared:
        if r.get("group_id"): groups.setdefault(r["group_id"], []).append(r)
    for gid, members in groups.items():
        if any(m["status"] != "prepared" for m in members):
            for m in members: m["status"] = "unavailable"; m["prepare"]["reason"] = f"group {gid}: a member is unavailable"
            continue
        if len(members) > 1:
            starts = [datetime.fromisoformat(m["prepare"]["acquired_start_utc"]) for m in members]
            ends = [datetime.fromisoformat(m["prepare"]["acquired_end_utc"]) for m in members]
            overlap = (min(ends) - max(starts)).total_seconds(); shortest = min((e - s).total_seconds() for s, e in zip(starts, ends))
            ok = shortest > 0 and overlap / shortest >= 0.8
            for m in members:
                m["prepare"]["group_sync"] = {"overlap_fraction": round(overlap / shortest, 3) if shortest else 0, "ok": ok}
                if not ok: m["status"] = "unavailable"; m["prepare"]["reason"] = f"group {gid}: intervals not synchronized"

    # editorial return-to-anchor: planner asks, prepare expands (one fetch, one render, two segments)

    for r in [r for r in prepared if r.get("return_minutes")]:

        ret = json.loads(json.dumps(r)); ret.pop("return_minutes", None)

        ret.update(role=r["role"] + "_return", duration_min=r["return_minutes"], lesson_id=None, group_id=None,

                   reason="Return to the anchor after the excursions.")

        prepared.append(ret)

    # fetch health: remember fetch failures so the planner stops re-picking them (read in plan_hour.load_inputs)

    fh_path = ROOT / "config" / "fetch_health.json"; fh = load_state(fh_path); fails = fh.setdefault("failures", [])

    now_utc = datetime.now().astimezone().astimezone(__import__("datetime").timezone.utc)

    for r in prepared:

        if r["status"] == "unavailable" and r["prepare"].get("cause") == "no sequence fetched this cycle":

            sp = r["observation_spec"]

            fails.append({"key": f'{sp["satellite"]}/{sp["sector"]}/{sp["product"]}', "view_key": sp["view_key"],

                          "at": now_utc.isoformat(timespec="seconds"), "reason": r["prepare"]["cause"], "proposal_id": prop["proposal_id"]})

    fh["failures"] = [f for f in fails if (now_utc - datetime.fromisoformat(f["at"])).days < 7]

    atomic_write(fh_path, json.dumps(fh, indent=2))

    out = {"proposal_id": prop["proposal_id"], "prepared_at_local": datetime.now().astimezone().isoformat(timespec="seconds"),
           "home": prop["home"], "items": prepared, "status": "prepared"}
    (PREP / f"{prop['proposal_id']}.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    (PREP / "latest.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    for r in prepared:
        pr = r["prepare"]
        print(f"[{r['status'].upper():11}] {r['role']:12} {r['observation_spec']['view_key']}  " +
              (f"frames={pr['frames']} {pr['acquired_start_utc']}..{pr['acquired_end_utc']} mp4={Path(pr['mp4']).name}" if r["status"] == "prepared" else (pr.get("reason", "") + (f"  [cause: {pr['cause']}]" if pr.get("cause") and pr.get("cause") != pr.get("reason") else ""))))
    n = sum(1 for r in prepared if r["status"] == "prepared")
    print(f"[DONE] {n}/{len(prepared)} prepared -> proposals/prepared/{prop['proposal_id']}.json")
    return 0 if n else 1

if __name__ == "__main__":
    with program_lock(OUT / ".program.lock", "prepare", wait_s=120) as held:
        if not held:
            print("[SKIP] program lock held by display tick for 120s; not preparing this cycle"); sys.exit(1)
        sys.exit(main())
