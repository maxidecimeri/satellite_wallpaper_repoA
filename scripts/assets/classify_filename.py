import argparse, json, pathlib, re, sys, collections

try:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from config_loader import REPO_ROOT
except Exception:
    REPO_ROOT = pathlib.Path.cwd()

STATIC_ROOT = REPO_ROOT / "static_backgrounds"

SEASON = {"winter":"winter","snowy":"winter","frozen":"winter",
          "spring":"spring","blossom":"spring","blossoms":"spring","bloom":"spring","tulip":"spring","tulips":"spring",
          "summer":"summer",
          "autumn":"autumn","fall":"autumn","foliage":"autumn"}
WEATHER = {"rain":"rain","rainy":"rain","storm":"storm","stormy":"storm","thunderstorm":"storm","thunder":"storm",
           "fog":"fog","foggy":"fog","mist":"fog","misty":"fog",
           "cloud":"cloudy","clouds":"cloudy","cloudy":"cloudy","overcast":"cloudy",
           "snow":"snow","snowfall":"snow","snowy":"snow",
           "clear":"clear","sunny":"clear"}
ENV = {"beach":"beach","shore":"coast","coast":"coast","coastal":"coast","cliffs":"coast","bay":"coast","cove":"coast",
       "desert":"desert","dunes":"desert","canyon":"canyon","gorge":"canyon",
       "forest":"forest","woods":"forest","jungle":"forest","rainforest":"forest",
       "mountain":"mountain","mountains":"mountain","peak":"mountain","summit":"mountain","alps":"mountain",
       "lake":"lake","lagoon":"lake","pond":"lake","river":"river","waterfall":"waterfall","falls":"waterfall",
       "glacier":"glacier","fjord":"fjord","island":"island","islands":"island","archipelago":"island",
       "city":"urban","skyline":"urban","downtown":"urban","harbor":"urban","harbour":"urban","bridge":"urban",
       "field":"field","fields":"field","meadow":"field","farmland":"field","vineyard":"field",
       "volcano":"volcanic","crater":"volcanic","cave":"cave","valley":"valley"}
BAND = {"sunrise":"morning","dawn":"morning","daybreak":"morning","morning":"morning",
        "afternoon":"afternoon","midday":"afternoon","noon":"afternoon",
        "sunset":"evening","dusk":"evening","evening":"evening","twilight":"evening",
        "night":"night","nighttime":"night","stars":"night","starry":"night","aurora":"night","moonlight":"night"}
SPACE = ("nebula","galaxy","ngc","messier","andromeda","hubble","webb","supernova","star cluster")

PROPER = re.compile(r"\b(snow|winter|summer|spring|autumn|storm|rain|cloud)\w*\s+"
                    r"(mountain|mountains|peak|lake|river|valley|island|bay|city|county|park|range|pass|hill|creek|canyon)\b", re.I)

CONF = {"season": 0.75, "weather": 0.70, "environment": 0.80, "band": 0.80, "space": 0.90}
PROTECTED_METHODS = ("user", "exif", "vision")

def finding(value, method, confidence):
    return {"value": value, "method": method, "confidence": confidence}

def is_empty(f):
    if not isinstance(f, dict):
        return f in (None, [], "")
    if f.get("method") in (None, "", "unknown"):
        return True
    v = f.get("value")
    return v in (None, [], "")

def name_of(rec):
    return (rec.get("source") or {}).get("original_filename") or (rec.get("file") or {}).get("path") or ""

def tokens(name):
    return set(re.findall(r"[a-z]+", name.lower().replace("_", " ")))

def decide(existing, proposed):
    """Returns 'set', 'override', or a reason to skip."""
    if is_empty(existing):
        return "set"
    if existing.get("method") in PROTECTED_METHODS:
        return "skip_protected"
    if proposed["confidence"] > existing.get("confidence", 0):
        same = existing.get("value") == proposed["value"]
        return "upgrade" if same else "override"
    return "skip_stronger"

def classify(rec):
    name = name_of(rec)
    low = " " + name.lower().replace("_", " ") + " "
    w = tokens(name)
    mw = set(re.findall(r"[a-z]+", PROPER.sub(" ", low)))
    out = {}

    s = {v for k, v in SEASON.items() if k in mw}
    if len(s) == 1:
        out["season"] = finding(s.pop(), "filename", CONF["season"])

    wx = sorted({v for k, v in WEATHER.items() if k in mw})
    if len(wx) > 1 and "clear" in wx:
        wx.remove("clear")
    if wx:
        out["weather"] = finding(wx, "filename", CONF["weather"])

    ev = sorted({v for k, v in ENV.items() if k in w})
    if ev:
        out["environment"] = finding(ev[:3], "filename", CONF["environment"])

    if any(t in low for t in SPACE):
        out["time_band"] = finding("night", "filename:space", CONF["space"])
    else:
        b = {v for k, v in BAND.items() if k in w}
        if len(b) == 1:
            out["time_band"] = finding(b.pop(), "filename", CONF["band"])

    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    stats = collections.Counter()
    samples = collections.defaultdict(list)
    overrides = []
    band_after = collections.Counter()

    paths = sorted(STATIC_ROOT.rglob("*.asset.json"))
    if args.limit:
        paths = paths[:args.limit]

    for p in paths:
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            stats["unreadable"] += 1
            continue
        vis = rec.setdefault("visual", {})
        found = classify(rec)
        nm = name_of(rec)[:56]
        touched = False

        for field, val in found.items():
            existing = vis.get(field)
            verdict = decide(existing, val)
            if verdict in ("set", "override", "upgrade"):
                if verdict == "override" and field == "time_band":
                    overrides.append((existing.get("value"), existing.get("method"), val["value"], nm))
                vis[field] = val
                stats[field + "_" + verdict] += 1
                touched = True
                if len(samples[field]) < 3:
                    shown = val["value"] if isinstance(val["value"], str) else ",".join(val["value"])
                    samples[field].append((str(shown), nm))
            else:
                stats[field + "_" + verdict] += 1

        tb = vis.get("time_band")
        band_after[(tb or {}).get("value") if not is_empty(tb) else None] += 1

        if touched:
            stats["records_changed"] += 1
            if args.apply:
                p.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")

    print(("APPLIED" if args.apply else "DRY RUN") + " over " + str(len(paths)) + " records")
    for k, v in sorted(stats.items()):
        print("   " + k.ljust(34) + str(v))
    print("")
    print("samples:")
    for field, rows in samples.items():
        print("  " + field)
        for val, nm in rows:
            print("     " + val.ljust(24) + nm)
    print("")
    print("time band after this pass:")
    for k, v in sorted(band_after.items(), key=lambda kv: (kv[0] is None, kv[0] or "")):
        print("   " + str(k).ljust(12) + str(v))
    print("")
    print("band overrides (legacy folder -> filename): " + str(len(overrides)))
    for was, meth, now, nm in overrides[:10]:
        print("     " + str(was).ljust(10) + "(" + str(meth) + ") -> " + now.ljust(9) + " " + nm)

if __name__ == "__main__":
    main()

