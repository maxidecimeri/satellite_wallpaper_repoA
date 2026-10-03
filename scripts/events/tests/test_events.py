import os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent.parent / "planner"))
import ingest_events as ie
import plan_hour as ph

NOW = datetime(2026, 10, 2, 18, 0, tzinfo=timezone.utc)
NHC = {"activeStorms": [{"id": "al092026", "name": "Humberto", "classification": "HU", "intensity": "120", "pressure": "945",
                         "latitudeNumeric": 25.4, "longitudeNumeric": -75.2, "movementDir": 315, "movementSpeed": 12,
                         "lastUpdate": "2026-10-02T15:00:00.000Z", "publicAdvisory": {"url": "https://nhc.example/adv"}}]}
EONET = {"events": [
    {"id": "EONET_1", "title": "Tropical Storm Humberto", "categories": [{"id": "severeStorms"}], "link": "https://eonet.example/1",
     "geometry": [{"date": "2026-10-02T12:00:00Z", "type": "Point", "coordinates": [-75.0, 25.3]}]},
    {"id": "EONET_2", "title": "Popocatepetl", "categories": [{"id": "volcanoes"}],
     "geometry": [{"date": "2026-10-01T12:00:00Z", "type": "Point", "coordinates": [-98.6, 19.0]}]},
    {"id": "EONET_3", "title": "Big Fire", "categories": [{"id": "wildfires"}],
     "geometry": [{"date": "2026-10-02T06:00:00Z", "type": "Polygon", "coordinates": [[[-120.0, 38.0], [-119.0, 38.0], [-119.0, 39.0], [-120.0, 39.0]]]}]},
    {"id": "EONET_4", "title": "Quake", "categories": [{"id": "earthquakes"}],
     "geometry": [{"date": "2026-10-02T06:00:00Z", "type": "Point", "coordinates": [10.0, 10.0]}]},
]}

class IngestTests(unittest.TestCase):
    def test_nhc(self):
        ev = ie.normalize_nhc(NHC, NOW); self.assertEqual(len(ev), 1); h = ev[0]
        self.assertEqual((h["type"], h["source"]), ("tropical_cyclone", "NHC")); self.assertGreater(h["severity"], 4.5)
        self.assertEqual(h["headline"], "Hurricane Humberto")

    def test_eonet_types_and_polygon_centroid(self):
        ev = {e["id"]: e for e in ie.normalize_eonet(EONET, NOW)}
        self.assertNotIn("eonet:EONET_4", ev)  # earthquakes are not satellite-visible
        self.assertEqual(ev["eonet:EONET_2"]["type"], "volcano")
        self.assertAlmostEqual(ev["eonet:EONET_3"]["lat"], 38.5); self.assertAlmostEqual(ev["eonet:EONET_3"]["lon"], -119.5)
        self.assertGreater(ev["eonet:EONET_3"]["severity"], ev["eonet:EONET_2"]["severity"] - 1.5)

    def test_merge_dedupes_storm_and_ranks(self):
        merged = ie.merge(ie.normalize_nhc(NHC, NOW), ie.normalize_eonet(EONET, NOW))
        self.assertEqual(merged[0]["id"], "nhc:al092026")
        self.assertNotIn("eonet:EONET_1", [e["id"] for e in merged])

class PlannerEventTests(unittest.TestCase):
    def _plan(self, events):
        cfg, cat, lessons, _ = ph.load_inputs(state_path=os.path.join(tempfile.gettempdir(), "no_such_planner_state.json"))
        return ph.plan(NOW, cfg, cat, lessons, {"displayed": [], "completed_lessons": [], "fetch_failures": [], "events": events})

    def test_hurricane_fills_event_slot(self):
        prop = self._plan(ie.normalize_nhc(NHC, NOW))
        ev = [i for i in prop["items"] if i["role"] == "event"]; self.assertEqual(len(ev), 1)
        spec = ev[0]["observation_spec"]
        self.assertEqual(spec["satellite"], "goes-19"); self.assertIn(spec["product"], ("geocolor", "band_13"))
        self.assertEqual(ev[0]["event_id"], "nhc:al092026"); self.assertIn("Humberto", ev[0]["caption"]["headline"])
        self.assertEqual(sum(i["duration_min"] + i.get("return_minutes", 0) for i in prop["items"]), 60)

    def test_no_events_leaves_slot_unfilled(self):
        prop = self._plan([])
        self.assertFalse([i for i in prop["items"] if i["role"] == "event"])
        self.assertTrue(any(u.startswith("event:") for u in prop["unfilled"]))

if __name__ == "__main__":
    unittest.main()
