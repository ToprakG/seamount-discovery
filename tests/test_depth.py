import tempfile
import unittest
from pathlib import Path

import numpy as np

from server.depth import DepthGrid


class DepthGridTests(unittest.TestCase):
    def test_ocean_and_land(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.npz"
            lat = np.array([-1.0, 0.0, 1.0], dtype=np.float32)
            lon = np.array([-1.0, 0.0, 1.0], dtype=np.float32)
            z = np.array([[-4000, -4000, 200],
                          [-4000, -3500, 200],
                          [100, 100, 100]], dtype=np.float32)
            np.savez(path, lat=lat, lon=lon, z=z)
            grid = DepthGrid(path)
            self.assertAlmostEqual(grid.depth_at(0.0, 0.0), 3500.0, places=1)
            self.assertIsNone(grid.depth_at(1.0, 1.0))
            self.assertAlmostEqual(grid.base_depth(0.0, 0.0, half_deg=1.0), 4000.0, places=1)


if __name__ == "__main__":
    unittest.main()
