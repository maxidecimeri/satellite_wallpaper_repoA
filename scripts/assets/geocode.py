"""Filename -> coordinates, via a specificity ladder against Nominatim.

Filenames in this corpus read "<subject>, <specific place>, <region>, <country>".
We query the trailing geographic segments as one full-context string, then fall
back to progressively broader tails. Results that are clearly not photograph
subjects (roads, buildings) or implausibly obscure are refused rather than
accepted at face value, so a failure degrades to a broader place instead of
pointing at the wrong one.
"""
import json, re, time, urllib.request
from pathlib import Path
from urllib.parse import urlencode

NOISE = {"sunrise","sunset","dawn","dusk","morning","afternoon","evening","night","aerial","view",
         "landscape","scenic","panorama","panoramic","beautiful","famous","top","elevated","horiz",
         "vert","wide","4k","8k","uhd","at","in","on","of","the","and","with","over","near","from",
         "a","an","to","by","light","lit","up","golden","hours","dramatic","distant"}
SUBJECTY = {"man","woman","boy","girl","people","jogging","running","swing","paraglider","boat",
            "fishing","dock","hiking","walking","couple","tourist","swimming"}
REJECT_CAT = {"highway","building","amenity","shop","office","man_made","railway"}
REJECT_ADDRTYPE = {"road","house_number","building","amenity","shop","office"}
LANDMARK_BOUNDARY = {"protected_area","national_park","nature_reserve"}
MIN_IMPORTANCE = 0.15
USER_AGENT = "satellite-wallpaper/1.0 (personal project)"

def segments(stem):
    s = re.sub(r"_(horiz|vert)$", "", stem)
    return [seg.replace("_", " ").strip() for seg in re.split(r"__+", s) if seg.strip()]

def _clean(seg):
    return " ".join(t for t in seg.split() if t.lower() not in NOISE)

def geo_tail(stem, max_segs=3):
    """Trailing geographic segments, specific first."""
    segs = [s for s in (_clean(x) for x in segments(stem)) if s]
    tail = []
    for seg in reversed(segs):
        low = seg.lower().split()
        if any(w in SUBJECTY for w in low) or len(low) > 5: break
        tail.append(seg)
        if len(tail) >= max_segs: break
    return list(reversed(tail))

def granularity(h):
    at, cat, typ = h.get("addresstype",""), h.get("category",""), h.get("type","")
    if at == "country" or typ == "country": return "country"
    if cat == "boundary":
        return "landmark" if typ in LANDMARK_BOUNDARY else "state"
    if at in ("state","province","region","county","state_district","ceremonial"): return "state"
    if cat in ("natural","leisure","tourism","historic","waterway","water"): return "landmark"
    if at in ("city","town","village","municipality","suburb","hamlet","island","archipelago"): return "city"
    if cat == "place": return "city"
    return "unknown"

def usable(h):
    if h.get("category") in REJECT_CAT: return False
    if h.get("addresstype") in REJECT_ADDRTYPE: return False
    if float(h.get("importance", 0)) < MIN_IMPORTANCE: return False
    return granularity(h) != "unknown"

DEFAULT_CACHE = Path(__file__).resolve().parent.parent.parent / "config" / "cache" / "geocode_cache.json"

class Geocoder:
    def __init__(self, cache_path=None, sleep=1.1):
        cache_path = cache_path or DEFAULT_CACHE
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache = json.loads(self.cache_path.read_text(encoding="utf-8")) if self.cache_path.exists() else {}
        self.sleep = sleep
        self.calls = 0

    def _query(self, q):
        if q in self.cache: return self.cache[q]
        self.calls += 1
        time.sleep(self.sleep)
        url = "https://nominatim.openstreetmap.org/search?" + urlencode(
            {"q": q, "format": "jsonv2", "limit": 3, "addressdetails": 1})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                j = json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return []          # not cached: a transient failure stays retryable
        self.cache[q] = j
        self.cache_path.write_text(json.dumps(self.cache), encoding="utf-8")
        return j

    def resolve(self, tail):
        """Walk the ladder; return the first rung with a usable hit."""
        for i in range(len(tail)):
            q = ", ".join(tail[i:])
            best = None
            for h in self._query(q):
                if not usable(h): continue
                s = float(h.get("importance", 0))
                if best is None or s > best[0]: best = (s, h)
            if best:
                h = best[1]
                return {"query": q, "lat": float(h["lat"]), "lon": float(h["lon"]),
                        "granularity": granularity(h),
                        "importance": round(float(h.get("importance", 0)), 3),
                        "display_name": h.get("display_name", ""),
                        "method": "nominatim"}
        return None
