import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import plan_hour as ph

NOW = datetime(2026, 9, 30, 16, 0, tzinfo=timezone.utc)

def _inputs():
    cfg, cat, lessons, _ = ph.load_inputs(state_path=os.path.join(tempfile.gettempdir(), "no_such_planner_state.json"))
    return cfg, cat, lessons

def _plan(displayed):
    cfg, cat, lessons = _inputs()
    return ph.plan(NOW, cfg, cat, lessons, {"displayed": displayed, "completed_lessons": [], "fetch_failures": []})

def _picked(prop):
    rows = [r for r in prop["audit"]["exploration"] if r["status"] == "selected"]
    return rows[0]["key"] if rows else None

class RegionTests(unittest.TestCase):
    def test_known_sectors_bucket_sensibly(self):
        cfg, cat, _ = _inputs()
        fp = lambda sk, seck: cat["satellites"][sk]["sectors"][seck]["footprint"]
        self.assertEqual(ph.region_of(cfg, fp("goes-19", "full_disk")), "atlantic_americas")
        self.assertEqual(ph.region_of(cfg, fp("goes-18", "full_disk")), "west_coast_epac")
        self.assertEqual(ph.region_of(cfg, fp("goes-19", "conus")), "north_america")
        self.assertEqual(ph.region_of(cfg, fp("gk2a", "full_disk")), "east_asia_wpac")

    def test_items_carry_region_and_anchor_holds(self):
        prop = _plan([])
        self.assertEqual(prop["items"][0]["observation_spec"]["view_key"], "GOES-19_East_752W_Full_Disk_GeoColor_CIRA")
        for it in prop["items"]:
            self.assertIn("region", it)

    def test_saturated_regions_rotate(self):
        cfg, cat, _ = _inputs()
        first = _picked(_plan([])); self.assertIsNotNone(first)
        sk, seck, _ = first.split("/")
        first_region = ph.region_of(cfg, cat["satellites"][sk]["sectors"][seck]["footprint"])
        names = [r["name"] for r in cfg["planner"]["regions"]] + ["north_america"]
        hist = [{"kind": "region", "key": n, "at": (NOW - timedelta(hours=3)).isoformat()} for n in names if n != first_region]
        hist.append({"kind": "region", "key": first_region, "at": (NOW - timedelta(minutes=20)).isoformat()})
        second = _picked(_plan(hist)); sk2, seck2, _ = second.split("/")
        self.assertNotEqual(ph.region_of(cfg, cat["satellites"][sk2]["sectors"][seck2]["footprint"]), first_region)

if __name__ == "__main__":
    unittest.main()
