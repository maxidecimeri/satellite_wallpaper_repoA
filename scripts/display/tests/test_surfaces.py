import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import surfaces as sf

def inv(*dims, pin=None):
    s = [{"id": f"s{i}", "width": w, "height": h, "we_monitor": i} for i, (w, h) in enumerate(dims, 1)]
    for x in s: x["orientation"] = sf.orientation(x["width"], x["height"])
    return {"surfaces": s, "satellite_surface": pin}

SCENE = {"layout": "one_satellite", "satellite": {"mp4": "x.mp4"}}
L, P = (2560, 1440), (1080, 1920)

class SurfaceTests(unittest.TestCase):
    def test_counts(self):
        for dims, statics in [((L,), 0), ((L, P), 1), ((L, P, L), 2), ((L, P, L, L), 3)]:
            a = sf.allocate(SCENE, inv(*dims))
            self.assertEqual(sum(1 for x in a if x["role"] == "satellite"), 1)
            self.assertEqual(sum(1 for x in a if x["role"] == "static"), statics)

    def test_portrait_preferred_then_pin_wins(self):
        self.assertEqual(sf.allocate(SCENE, inv(L, P, L))[0]["surface"], "s2")
        self.assertEqual(sf.allocate(SCENE, inv(L, P, L, pin="s3"))[0]["surface"], "s3")

    def test_single_landscape_still_gets_satellite(self):
        self.assertEqual(sf.allocate(SCENE, inv(L))[0]["role"], "satellite")

    def test_declared_layouts_not_executable(self):
        with self.assertRaises(NotImplementedError):
            sf.allocate({"layout": "satellite_compare"}, inv(L, P, L))
        with self.assertRaises(ValueError):
            sf.allocate({"layout": "nonsense"}, inv(L, P, L))

    def test_empty_inventory(self):
        self.assertEqual(sf.allocate(SCENE, {"surfaces": []}), [])

if __name__ == "__main__":
    unittest.main()
