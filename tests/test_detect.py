import unittest

import numpy as np

from seamount_pipeline.detect import DetectorConfig, find_candidates


class DetectorSmokeTests(unittest.TestCase):
    def test_finds_three_synthetic_peaks(self):
        n = 360
        yy, xx = np.mgrid[0:n, 0:n]
        z = np.random.default_rng(7).normal(0.0, 3.7, (n, n))
        for cx, cy, sigma, amp in [(90, 90, 4, 70), (190, 160, 6, 50), (260, 250, 3, 30)]:
            z += amp * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma ** 2))
        candidates = find_candidates(z, DetectorConfig(min_area_km2=20.0))
        self.assertGreaterEqual(len(candidates), 3)
        self.assertTrue(all(c.vgg_peak_e > 12.0 for c in candidates))
        self.assertTrue(all(1.0 <= c.aspect_ratio <= 2.5 for c in candidates))
        self.assertTrue(all(c.circularity <= 1.0 for c in candidates))


if __name__ == "__main__":
    unittest.main()
