import os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import plan_hour as ph

NOW = datetime(2026, 9, 27, 16, 0, tzinfo=timezone.utc)

def _plan(anchor=True):
    cfg, cat, lessons, _ = ph.load_inputs(state_path=os.path.join(tempfile.gettempdir(), "no_such_planner_state.json"))
    if not anchor:
        cfg["planner"].pop("anchor", None)
    return ph.plan(NOW, cfg, cat, lessons, {"displayed": [], "completed_lessons": []}), cfg

class AnchorTests(unittest.TestCase):
    def test_anchor_is_home(self):
        prop, _ = _plan(); h = prop["items"][0]; s = h["observation_spec"]
        self.assertEqual((h["role"], s["satellite"], s["sector"], s["product"]), ("home", "goes-19", "full_disk", "geocolor"))

    def test_return_segment_and_full_hour(self):
        prop, cfg = _plan(); PL = cfg["planner"]; h = prop["items"][0]
        if len(prop["items"]) > 1:
            self.assertGreaterEqual(h.get("return_minutes", 0), PL["min_item_minutes"])
        self.assertEqual(sum(i["duration_min"] + i.get("return_minutes", 0) for i in prop["items"]), PL["hour_minutes"])

    def test_without_anchor_no_return(self):
        prop, _ = _plan(anchor=False)
        self.assertNotIn("return_minutes", prop["items"][0])

if __name__ == "__main__":
    unittest.main()
