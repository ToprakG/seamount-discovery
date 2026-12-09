import math
import unittest

import numpy as np

from seamount_pipeline.filters import (
    FilterConfig,
    chain_flags,
    evaluate_candidate,
    gaussian_fit_metrics,
    structure_tensor_metrics,
)
from seamount_pipeline.models import Candidate


def _candidate(**kw):
    base = dict(
        lon=0.0, lat=0.0, vgg_peak_e=40.0, contour_area_km2=200.0,
        sigma_km=5.0, aspect_ratio=1.1, azimuth_deg=0.0, jaccard=0.9,
        circularity=1.0,
    )
    base.update(kw)
    return Candidate(**base)


class FilterTests(unittest.TestCase):
    def test_profiles_relax_in_the_documented_order(self):
        current = FilterConfig()
        balanced = FilterConfig.balanced()
        recall = FilterConfig.recall_first()
        self.assertGreater(balanced.max_aspect_ratio, current.max_aspect_ratio)
        self.assertGreater(recall.max_aspect_ratio, balanced.max_aspect_ratio)
        self.assertLess(recall.min_gaussian_r2, current.min_gaussian_r2)
        self.assertLess(recall.min_center_fraction, current.min_center_fraction)
        self.assertGreater(recall.max_linear_coherence, current.max_linear_coherence)
        self.assertEqual(recall.min_area_km2, current.min_area_km2)

    def test_circular_gaussian_passes(self):
        n = 100
        yy, xx = np.mgrid[0:n, 0:n]
        z = 40.0 * np.exp(-((xx - 50) ** 2 + (yy - 50) ** 2) / (2 * 5 ** 2))
        d = evaluate_candidate(z, _candidate(sigma_km=9.25, aspect_ratio=1.0), 50, 50, FilterConfig(pixel_km=1.85))
        self.assertTrue(d.accepted, d)
        self.assertGreater(d.metrics["gf_r2"], 0.8)
        self.assertGreater(d.metrics["gf_center_fraction"], 0.8)

    def test_structure_tensor_separates_ridge_from_cone(self):
        n = 100
        yy, xx = np.mgrid[0:n, 0:n]
        cone = 40.0 * np.exp(-((xx - 50) ** 2 + (yy - 50) ** 2) / (2 * 5 ** 2))
        ridge = 40.0 * np.exp(-((xx - 50) ** 2 / (2 * 2.5 ** 2) + (yy - 50) ** 2 / (2 * 14 ** 2)))
        cone_st = structure_tensor_metrics(cone, 50, 50)
        ridge_st = structure_tensor_metrics(ridge, 50, 50)
        self.assertGreater(ridge_st["coherence"], cone_st["coherence"])
        self.assertGreater(ridge_st["coherence"], 0.7)

    def test_linear_ridge_rejected(self):
        n = 100
        yy, xx = np.mgrid[0:n, 0:n]
        ridge = 40.0 * np.exp(-((xx - 50) ** 2 / (2 * 2.5 ** 2) + (yy - 50) ** 2 / (2 * 14 ** 2)))
        c = _candidate(aspect_ratio=2.0, contour_area_km2=500.0, sigma_km=7.0)
        d = evaluate_candidate(ridge, c, 50, 50, FilterConfig(pixel_km=1.85))
        self.assertFalse(d.accepted)
        self.assertEqual(d.reason, "linear_fabric", d)

    def test_gaussian_fit_center_fraction(self):
        n = 80
        yy, xx = np.mgrid[0:n, 0:n]
        z = 30.0 * np.exp(-((xx - 20) ** 2 + (yy - 20) ** 2) / (2 * 4 ** 2))
        m = gaussian_fit_metrics(z, 60, 60, 4.0, 4.0, 0.0)
        self.assertLess(m["center_fraction"], 0.1)

    def test_chain_of_four_is_flagged(self):
        cands = [
            _candidate(lon=10.0 + i * 0.15, lat=0.0, azimuth_deg=0.0, aspect_ratio=2.2)
            for i in range(4)
        ]
        flags, counts = chain_flags(cands, FilterConfig())
        self.assertIn(0, flags)
        self.assertGreaterEqual(counts[0], 4)

    def test_chain_of_three_is_not_flagged(self):
        cands = [
            _candidate(lon=10.0 + i * 0.15, lat=0.0, azimuth_deg=0.0, aspect_ratio=2.2)
            for i in range(3)
        ]
        flags, _ = chain_flags(cands, FilterConfig())
        self.assertFalse(flags)

    def test_sio_catalog_match_when_available(self):
        from server.catalog import SioCatalog
        cat = SioCatalog()
        if cat.index is None:
            self.skipTest("SIO catalog not staged")
        m = cat.match(-0.508333333333, -7.80833333333, 2100.0, 16.0)
        self.assertIsNotNone(m)
        self.assertLessEqual(m.distance_km, 1.0)
        self.assertTrue(m.name.startswith("KW-"))


if __name__ == "__main__":
    unittest.main()
