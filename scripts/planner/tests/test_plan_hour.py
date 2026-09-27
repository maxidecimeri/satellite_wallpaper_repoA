import copy, hashlib, json, sys, unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "planner")); sys.path.insert(0, str(ROOT))
import plan_hour as ph

NIGHT = datetime(2026, 9, 20, 3, 0, tzinfo=timezone.utc)   # 23:00 EDT previous evening in Atlanta
DAY   = datetime(2026, 9, 20, 17, 0, tzinfo=timezone.utc)  # 13:00 EDT

class PlanHourTests(unittest.TestCase):
    def setUp(self):
        self.cfg, self.cat, self.lessons, self.state = ph.load_inputs()
        self.state = {"displayed": [], "completed_lessons": []}

    def test_pure_and_reproducible(self):
        sp = ROOT / "config" / "planner_state.json"; before = hashlib.sha256(sp.read_bytes()).hexdigest() if sp.exists() else None
        a = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, copy.deepcopy(self.state))
        b = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, copy.deepcopy(self.state))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        after = hashlib.sha256(sp.read_bytes()).hexdigest() if sp.exists() else None
        self.assertEqual(before, after, "plan() must not touch planner_state.json")

    def test_budget_fills_hour_exactly(self):
        for now in (NIGHT, DAY):
            p = ph.plan(now, self.cfg, self.cat, self.lessons, self.state)
            self.assertEqual(sum(i["duration_min"] + i.get("return_minutes", 0) for i in p["items"]), self.cfg["planner"]["hour_minutes"])
            for i in p["items"]:
                self.assertGreaterEqual(i["duration_min"], self.cfg["planner"]["min_item_minutes"])

    def test_event_absent_without_positions(self):
        p = ph.plan(DAY, self.cfg, self.cat, self.lessons, self.state)
        self.assertFalse(any(i["role"] == "event" for i in p["items"]))
        self.assertTrue(any(u.startswith("event") for u in p["unfilled"]))

    def test_daytime_only_products_gated_at_night(self):
        p = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, self.state)
        for i in p["items"]:
            s = i["observation_spec"]; prod = self.cat["satellites"][s["satellite"]]["products"][s["product"]]
            if prod["daytime_only"]:
                fp = self.cat["satellites"][s["satellite"]]["sectors"][s["sector"]]["footprint"]
                self.assertEqual(ph.fp_illum(fp, NIGHT), "day", f"{s['view_key']} scheduled where it is not day")

    def test_lesson_prerequisites_respected(self):
        p = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, self.state)
        chosen = {i["lesson_id"] for i in p["items"] if i.get("lesson_id")}
        for lid in chosen:
            self.assertEqual(self.lessons[lid].get("prerequisites", []), [], "only prerequisite-free lessons with empty history")

    def test_lesson_group_is_synchronized(self):
        p = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, self.state)
        groups = {}
        for i in p["items"]:
            if i.get("group_id"): groups.setdefault(i["group_id"], []).append(i["observation_spec"])
        for gid, specs in groups.items():
            self.assertEqual(len({(s["satellite"], s["sector"], s["frames"], s["step_min"]) for s in specs}), 1, f"{gid} members differ")

    def test_time_model_explicit(self):
        p = ph.plan(DAY, self.cfg, self.cat, self.lessons, self.state)
        for i in p["items"]:
            s = i["observation_spec"]
            self.assertEqual(s["window_min"], s["frames"] * s["step_min"]); self.assertGreater(s["loop_seconds"], 0)

    def test_cooldown_rotates_exploration(self):
        p1 = ph.plan(DAY, self.cfg, self.cat, self.lessons, self.state)
        x1 = next(i for i in p1["items"] if i["role"] == "exploration")["observation_spec"]
        fam = self.cat["satellites"][x1["satellite"]]["products"][x1["product"]]["family"]
        st = {"displayed": [{"kind": "family", "key": fam, "at": DAY.isoformat()}, {"kind": "satellite", "key": x1["satellite"], "at": DAY.isoformat()}], "completed_lessons": []}
        p2 = ph.plan(DAY, self.cfg, self.cat, self.lessons, st)
        x2 = next(i for i in p2["items"] if i["role"] == "exploration")["observation_spec"]
        self.assertNotEqual((x1["satellite"], x1["product"]), (x2["satellite"], x2["product"]))

    def test_no_home_coverage_is_graceful(self):
        cfg = copy.deepcopy(self.cfg); cfg["home"] = {"lat": -85.0, "lon": 0.0, "label": "Antarctic plateau"}
        p = ph.plan(DAY, cfg, self.cat, self.lessons, self.state)
        self.assertTrue(any(u.startswith("home") for u in p["unfilled"]))
        self.assertEqual(sum(i["duration_min"] + i.get("return_minutes", 0) for i in p["items"]), cfg["planner"]["hour_minutes"])

    def test_no_duplicate_observations(self):
        for now in (NIGHT, DAY):
            p = ph.plan(now, self.cfg, self.cat, self.lessons, self.state)
            keys = [i["observation_spec"]["view_key"] for i in p["items"]]
            self.assertEqual(len(keys), len(set(keys)), f"duplicate observation in proposal: {keys}")

    def test_terminator_is_computed_not_assumed(self):
        night_box = {"type": "bbox", "lat": [10, 30], "lon": [-170, -150]}      # central Pacific, ~01:00 local at 12Z
        at_12z = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
        self.assertFalse(ph.terminator_in(night_box, at_12z))
        self.assertEqual(ph.fp_illum(night_box, at_12z), "night")
        disk = self.cat["satellites"]["goes-19"]["sectors"]["full_disk"]["footprint"]
        self.assertTrue(ph.terminator_in(disk, at_12z))

    def test_audit_has_one_selected_per_filled_role(self):
        p = ph.plan(NIGHT, self.cfg, self.cat, self.lessons, self.state)
        for role, rows in p["audit"].items():
            n_sel = sum(1 for r in rows if r["status"] == "selected")
            self.assertLessEqual(n_sel, 1, role)
            for r in rows: self.assertIn(r["status"], ("selected", "eligible", "ineligible")); self.assertTrue(r["reason"])

    def test_exploration_ties_break_by_preference_not_alphabet(self):
        p = ph.plan(DAY, self.cfg, self.cat, self.lessons, self.state)
        rows = p["audit"]["exploration"]; sel = next(r for r in rows if r["status"] == "selected")
        pref = {pk: i for i, (_, pk) in enumerate(ph.EXPLORE_PREFS)}
        top = max(r.get("score", 0) for r in rows if r["status"] in ("selected", "eligible"))
        tied = [r for r in rows if r["status"] in ("selected", "eligible") and r.get("score") == top]
        self.assertEqual(min(pref[r["key"].split("/")[-1]] for r in tied), pref[sel["key"].split("/")[-1]])

if __name__ == "__main__":
    unittest.main(verbosity=2)
