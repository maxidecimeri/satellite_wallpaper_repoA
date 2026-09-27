import os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import plan_hour as ph

NOW = datetime(2026, 9, 27, 16, 0, tzinfo=timezone.utc)

def _plan(failures=()):
    cfg, cat, lessons, _ = ph.load_inputs(state_path=os.path.join(tempfile.gettempdir(), "no_such_planner_state.json"))
    state = {"displayed": [], "completed_lessons": [], "fetch_failures": list(failures)}
    return ph.plan(NOW, cfg, cat, lessons, state), cat

def _picked(prop):
    rows = [r for r in prop["audit"]["exploration"] if r["status"] == "selected"]
    return rows[0]["key"] if rows else None

class FetchHealthTests(unittest.TestCase):
    def test_recent_failure_moves_the_pick(self):
        prop, _ = _plan(); first = _picked(prop); self.assertIsNotNone(first)
        prop2, _ = _plan([{"key": first, "at": NOW.isoformat(), "reason": "test"}])
        self.assertNotEqual(_picked(prop2), first)
        self.assertTrue(any(r["key"] == first and r["reason"] == "fetch failed within 24h" for r in prop2["audit"]["exploration"]))

    def test_no_hourly_pick(self):
        prop, cat = _plan(); k = _picked(prop)
        if k:
            sk, _, pk = k.split("/")
            self.assertNotIn("hourly", cat["satellites"][sk]["products"][pk].get("title", "").lower())

if __name__ == "__main__":
    unittest.main()
