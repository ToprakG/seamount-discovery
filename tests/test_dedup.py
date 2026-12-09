import unittest

from seamount_pipeline.dedup import CatalogIndex, haversine_km


class CatalogIndexTests(unittest.TestCase):
    def test_nearest_and_radius(self):
        idx = CatalogIndex(
            lon=[-110.0, 10.0, 150.0],
            lat=[-20.0, 0.0, 40.0],
        )
        match = idx.nearest(-110.1, -20.1)
        self.assertEqual(match.index, 0)
        self.assertLess(match.distance_km, 20.0)
        self.assertIn(1, idx.within(10.05, 0.05, radius_km=20.0))
        self.assertNotIn(1, idx.within(10.05, 0.05, radius_km=0.1))

    def test_haversine_antimeridian(self):
        d = haversine_km(179.9, 0.0, -179.9, 0.0)
        self.assertLess(d, 30.0)
        self.assertGreater(d, 20.0)


if __name__ == "__main__":
    unittest.main()
