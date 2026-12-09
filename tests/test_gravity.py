import math
import unittest

import numpy as np

from seamount_pipeline.gravity import (
    cone_volume,
    fit_profile,
    gaussian_volume,
    invert_height,
    phi,
    sediment_corrected_height,
    vgg_peak,
    vgg_profile,
)
from seamount_pipeline.score import confidence


class GravityModelTests(unittest.TestCase):
    def test_peak_matches_profile_at_zero(self):
        h, s, d = 1000.0, 2400.0, 4000.0
        peak = vgg_peak(h, s, d)
        profile = vgg_profile(0.0, h, s, d, nk=8000)[0]
        self.assertAlmostEqual(peak, profile, delta=0.1)

    def test_known_value(self):
        # Calibration value used in the specification.
        self.assertAlmostEqual(vgg_peak(1000.0, 2400.0, 4000.0), 45.85, delta=0.1)

    def test_invert_roundtrip(self):
        h, s, d = 1000.0, 2400.0, 4000.0
        g = vgg_peak(h, s, d)
        self.assertAlmostEqual(invert_height(g, s, d), h, delta=1.0)

    def test_profile_fit_recovers_height(self):
        h, s, d = 900.0, 2160.0, 3800.0
        r = np.linspace(0.0, 20000.0, 25)
        gamma = vgg_profile(r, h, s, d, nk=4000)
        fit = fit_profile(r, gamma, d, nk=3000)
        self.assertLess(abs(fit.height - h), 80.0, msg=fit)
        self.assertLess(abs(fit.sigma - s), 300.0, msg=fit)
        self.assertGreater(fit.r2, 0.98, msg=fit)

    def test_volumes(self):
        h, s = 1000.0, 2400.0
        self.assertAlmostEqual(gaussian_volume(h, s) / 1e9, 36.19, delta=0.05)
        self.assertAlmostEqual(cone_volume(h, s) / 1e9, 54.29, delta=0.05)
        self.assertAlmostEqual(cone_volume(h, s) / gaussian_volume(h, s), 1.5)

    def test_sediment_correction_increases_height(self):
        self.assertGreater(sediment_corrected_height(1000.0, 500.0), 1000.0)
        self.assertEqual(sediment_corrected_height(1000.0, 0.0), 1000.0)

    def test_phi_positive(self):
        for s in (500.0, 1000.0, 2400.0, 8000.0):
            self.assertGreater(phi(s, 4000.0), 0.0)


class ScoreTests(unittest.TestCase):
    def test_high_evidence_scores_higher(self):
        good, _ = confidence(
            delta_vgg_e=40.0, noise_e=3.7, aspect_ratio=1.1, jaccard=0.9,
            fit_r2=0.95, base_depth_m=3500.0, lat_deg=10.0,
            distance_to_track_km=40.0, distance_to_catalog_km=30.0,
            sediment_thickness_m=100.0,
        )
        poor, _ = confidence(
            delta_vgg_e=8.0, noise_e=5.0, aspect_ratio=2.4, jaccard=0.6,
            fit_r2=0.5, base_depth_m=6000.0, lat_deg=68.0,
            distance_to_track_km=2.0, distance_to_catalog_km=3.0,
            sediment_thickness_m=2500.0,
        )
        self.assertGreater(good, 0.8)
        self.assertLess(poor, 0.5)


if __name__ == "__main__":
    unittest.main()
