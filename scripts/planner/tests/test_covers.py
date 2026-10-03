import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import plan_hour as ph

APPROX = {"type": "bbox", "lat": [14, 53], "lon": [-175, -105], "approx": True}
EXACT = {"type": "bbox", "lat": [14, 53], "lon": [-175, -105]}

class CoversTests(unittest.TestCase):
    def test_near_edge_point_rejected_for_approx_bbox(self):
        self.assertFalse(ph.covers(APPROX, 23.2, -173.1))   # Hurricane Nolo, central Pacific
        self.assertTrue(ph.covers(EXACT, 23.2, -173.1))

    def test_interior_point_still_covered(self):
        self.assertTrue(ph.covers(APPROX, 35.0, -120.0))

    def test_disk_still_covers_it(self):
        self.assertTrue(ph.covers({"type": "disk", "center_lat": 0.0, "center_lon": -137.0, "max_angle_deg": 75.0}, 23.2, -173.1))

if __name__ == "__main__":
    unittest.main()
