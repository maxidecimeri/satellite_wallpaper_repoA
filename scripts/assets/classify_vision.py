import argparse, hashlib, json, pathlib, re, sys, time, collections

try:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from config_loader import REPO_ROOT
except Exception:
    REPO_ROOT = pathlib.Path.cwd()

STATIC_ROOT = REPO_ROOT / "static_backgrounds"
CACHE_PATH = REPO_ROOT / "config" / "cache" / "vision_cache.json"
MODEL_ID = "Qwen/Qwen3-VL-8B-Instruct"

BANDS = ["morning", "afternoon", "evening", "night"]
SEASONS = ["winter", "spring", "summer", "autumn"]
WEATHER = ["clear", "cloudy", "overcast", "rain", "storm", "fog", "snow"]
ENVIRONMENT = ["beach", "coast", "desert", "canyon", "forest", "mountain", "lake", "river",
               "waterfall", "glacier", "fjord", "island", "urban", "field", "volcanic",
               "cave", "valley", "grassland", "wetland", "space", "underwater", "interior",
               "abstract", "studio", "aerial"]

PROMPT = (
    "Classify this photograph. Answer with JSON only, no other text.\n"
    '{"time_band": one of ' + str(BANDS) + ' or null,\n'
    ' "season": one of ' + str(SEASONS) + ' or null,\n'
    ' "weather": a list of zero or more of ' + str(WEATHER) + ',\n'
    ' "environment": a list of one to three of ' + str(ENVIRONMENT) + '}\n'
    "Use null freely. Many images show no place and no outdoor conditions at all: "
    "an abstract composition, a studio still life, a graphic or an artwork, a "
    "telescope image. For those give environment ['abstract'] or "
    "['studio'] and null for time_band, season and weather. Only give time_band, "
    "season or weather when the image actually shows outdoor daylight or sky. "
    "Judge time_band from the light itself, not from the subject. A photograph of "
    "the night sky or of space is night. A macro or close-up of a real subject is "
    "not abstract: give its light and season if visible, and omit environment."
)

def load_cache():
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def save_cache(cache):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")

def finding(value, confidence=0.85):
    return {"value": value, "method": "vision", "confidence": confidence}

def is_empty(f):
    if not isinstance(f, dict):
        return f in (None, [], "")
    if f.get("method") in (None, "", "unknown"):
        return True
    return f.get("value") in (None, [], "")

def needs_work(rec):
    vis = rec.get("visual") or {}
    return any(is_empty(vis.get(k)) for k in ("time_band", "season", "weather", "environment"))

def sha_of(rec, img):
    s = ((rec.get("file") or {}).get("sha256"))
    if s:
        return s
    h = hashlib.sha256()
    with open(img, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def parse_reply(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    out = {}
    tb = d.get("time_band")
    if tb in BANDS:
        out["time_band"] = tb
    se = d.get("season")
    if se in SEASONS:
        out["season"] = se
    wx = [w for w in (d.get("weather") or []) if w in WEATHER]
    if wx:
        out["weather"] = wx
    ev = [e for e in (d.get("environment") or []) if e in ENVIRONMENT][:3]
    if ev:
        out["environment"] = ev
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--max-side", type=int, default=896)
    args = ap.parse_args()

    import torch
    from PIL import Image
    from transformers import Qwen3VLForConditionalGeneration, AutoProcessor

    paths = []
    for rec_path in sorted(STATIC_ROOT.rglob("*.asset.json")):
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not needs_work(rec):
            continue
        img = rec_path.with_name(rec_path.name[:-len(".asset.json")])
        if img.exists():
            paths.append((rec_path, img, rec))
    total_pending = len(paths)
    if args.limit:
        paths = paths[:args.limit]

    print("records needing classification: " + str(total_pending) + "; this run: " + str(len(paths)))
    if not paths:
        return

    cache = load_cache()
    print("loading " + MODEL_ID + " ...")
    t0 = time.time()
    model = Qwen3VLForConditionalGeneration.from_pretrained(MODEL_ID, dtype="auto", device_map="auto")
    processor = AutoProcessor.from_pretrained(MODEL_ID)
    print("model ready in " + str(round(time.time() - t0, 1)) + "s")

    stats = collections.Counter()
    samples = []
    t0 = time.time()

    for i, (rec_path, img_path, rec) in enumerate(paths, 1):
        key = sha_of(rec, img_path)
        got = cache.get(key)
        if got is None:
            try:
                im = Image.open(img_path).convert("RGB")
                im.thumbnail((args.max_side, args.max_side))
            except Exception as e:
                stats["image_error"] += 1
                continue
            messages = [{"role": "user", "content": [
                {"type": "image", "image": im},
                {"type": "text", "text": PROMPT}]}]
            try:
                inputs = processor.apply_chat_template(
                    messages, tokenize=True, add_generation_prompt=True,
                    return_dict=True, return_tensors="pt").to(model.device)
                with torch.inference_mode():
                    out = model.generate(**inputs, max_new_tokens=160, do_sample=False)
                trimmed = out[0][inputs["input_ids"].shape[-1]:]
                reply = processor.decode(trimmed, skip_special_tokens=True)
            except Exception as e:
                stats["generate_error"] += 1
                print("   ERROR " + img_path.name[:40] + ": " + str(e)[:110])
                continue
            got = parse_reply(reply)
            if got is None:
                stats["unparseable"] += 1
                continue
            cache[key] = got
            stats["inferred"] += 1
        else:
            stats["cached"] += 1

        vis = rec.setdefault("visual", {})
        touched = False
        for field in ("time_band", "season", "weather", "environment"):
            if field not in got:
                continue
            cur = vis.get(field)
            if not is_empty(cur) and (cur.get("method") in ("user", "exif") or cur.get("confidence", 0) >= 1.0):
                stats[field + "_kept_authoritative"] += 1
                continue
            if not is_empty(cur):
                stats[field + ("_confirm" if cur.get("value") == got[field] else "_override")] += 1
            vis[field] = finding(got[field])
            stats[field + "_set"] += 1
            touched = True

        if touched and args.apply:
            rec_path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        if touched:
            stats["records_changed"] += 1
        if len(samples) < 8:
            samples.append((img_path.name[:46], got))

        if i % 10 == 0 or i == len(paths):
            el = time.time() - t0
            print("   " + str(i) + "/" + str(len(paths)) + "  " + str(round(el / i, 2)) + "s/img")
            save_cache(cache)

    save_cache(cache)
    print("")
    print(("APPLIED" if args.apply else "DRY RUN") + " over " + str(len(paths)) + " images")
    for k, v in sorted(stats.items()):
        print("   " + k.ljust(30) + str(v))
    print("")
    print("samples:")
    for nm, g in samples:
        print("   " + nm.ljust(48) + json.dumps(g))
    rate = (time.time() - t0) / max(len(paths), 1)
    print("")
    print("at " + str(round(rate, 2)) + "s/img, the remaining " + str(total_pending) +
          " would take about " + str(round(total_pending * rate / 60, 1)) + " min")

if __name__ == "__main__":
    main()

