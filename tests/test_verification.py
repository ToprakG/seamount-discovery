import unittest

from shapely.geometry import box

from server.verification import _sample_circle, _sampled_coverage


class CoverageTests(unittest.TestCase):
    def test_sample_circle_has_center_and_rings(self):
        pts = _sample_circle(0.0, 0.0, 10.0)
        self.assertEqual(len(pts), 25)
        self.assertEqual(pts[0], (0.0, 0.0))

    def test_full_polygon_covers_everything(self):
        poly = box(-1.0, -1.0, 1.0, 1.0)
        self.assertEqual(_sampled_coverage([poly], 0.0, 0.0, 10.0), 1.0)

    def test_empty_polygon_set_is_zero(self):
        self.assertEqual(_sampled_coverage([], 0.0, 0.0, 10.0), 0.0)

    def test_half_plane_coverage_is_sampled(self):
        poly = box(0.0, -1.0, 1.0, 1.0)
        frac = _sampled_coverage([poly], 0.0, 0.0, 10.0)
        self.assertGreater(frac, 0.55)
        self.assertLess(frac, 0.75)

    def test_radius_scales_the_circle(self):
        poly = box(-0.2, -0.2, 0.2, 0.2)  # ~44 x 44 km
        small = _sampled_coverage([poly], 0.0, 0.0, 5.0)
        large = _sampled_coverage([poly], 0.0, 0.0, 50.0)
        self.assertGreater(small, 0.9)
        self.assertLess(large, small)


if __name__ == "__main__":
    unittest.main()
