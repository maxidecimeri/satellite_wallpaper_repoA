import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assets.asset_record import append_correction, load_corrections, effective_record


def rec_with(band="evening", method="vision", sha="abc123"):
    return {"file": {"sha256": sha},
            "visual": {"time_band": {"value": band, "method": method, "confidence": 0.85},
                       "season": {"value": None, "method": "unknown", "confidence": 0.0}}}


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "corrections.jsonl"

    def test_user_correction_overrides_vision(self):
        append_correction("abc123", "x.jpg", "time_band", "evening", "vision",
                          "morning", "wrong_time_estimate", path=self.tmp)
        eff = effective_record(rec_with(), load_corrections(self.tmp))
        self.assertEqual(eff["visual"]["time_band"]["value"], "morning")
        self.assertEqual(eff["visual"]["time_band"]["method"], "user")
        self.assertEqual(eff["visual"]["time_band"]["confidence"], 1.0)

    def test_original_finding_survives(self):
        append_correction("abc123", "x.jpg", "time_band", "evening", "vision",
                          "morning", "wrong_time_estimate", path=self.tmp)
        original = rec_with()
        eff = effective_record(original, load_corrections(self.tmp))
        self.assertEqual(original["visual"]["time_band"]["value"], "evening")
        self.assertEqual(original["visual"]["time_band"]["method"], "vision")
        self.assertEqual(eff["visual"]["time_band"]["superseded"], "vision")

    def test_other_assets_untouched(self):
        append_correction("abc123", "x.jpg", "time_band", "evening", "vision",
                          "morning", "wrong_time_estimate", path=self.tmp)
        other = rec_with(sha="different")
        eff = effective_record(other, load_corrections(self.tmp))
        self.assertEqual(eff["visual"]["time_band"]["value"], "evening")

    def test_latest_correction_wins(self):
        append_correction("abc123", "x.jpg", "time_band", "evening", "vision",
                          "morning", "wrong_time_estimate", path=self.tmp)
        append_correction("abc123", "x.jpg", "time_band", "morning", "user",
                          "afternoon", "wrong_band_boundary", path=self.tmp)
        eff = effective_record(rec_with(), load_corrections(self.tmp))
        self.assertEqual(eff["visual"]["time_band"]["value"], "afternoon")

    def test_correction_type_recorded(self):
        append_correction("abc123", "x.jpg", "time_band", "evening", "vision",
                          "afternoon", "wrong_band_boundary", path=self.tmp)
        line = json.loads(self.tmp.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(line["correction_type"], "wrong_band_boundary")
        self.assertEqual(line["previous_method"], "vision")

    def test_list_field_correction(self):
        append_correction("abc123", "x.jpg", "environment", ["abstract"], "vision",
                          ["coast", "cliffs"], path=self.tmp)
        eff = effective_record(rec_with(), load_corrections(self.tmp))
        self.assertEqual(eff["visual"]["environment"]["value"], ["coast", "cliffs"])

    def test_no_corrections_returns_record_unchanged(self):
        r = rec_with()
        self.assertIs(effective_record(r, {}), r)


if __name__ == "__main__":
    unittest.main()
