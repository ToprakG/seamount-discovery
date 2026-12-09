import unittest

from server.regional_archives import _arcgis_geom, _arcgis_nearest, _hav


class RegionalArchiveTests(unittest.TestCase):
    def test_line_geometry_distance(self):
        geom = {"paths": [[[0.0, 0.0], [1.0, 0.0]]]}
        features = [{"geometry": geom}]
        self.assertEqual(_arcgis_nearest(features, 0.0, 0.0), 0.0)
        d = _arcgis_nearest(features, 0.1, 0.0)
        self.assertAlmostEqual(d, 11.1, places=1)

    def test_polygon_geometry_distance_inside_is_zero(self):
        ring = [[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0], [-1.0, -1.0]]
        self.assertIsNotNone(_arcgis_geom({"rings": [ring]}))
        self.assertEqual(_arcgis_nearest([{"geometry": {"rings": [ring]}}], 0.0, 0.0), 0.0)

    def test_haversine(self):
        self.assertAlmostEqual(_hav(0.0, 0.0, 0.0, 1.0), 111.19, places=1)


if __name__ == "__main__":
    unittest.main()
