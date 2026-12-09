"""Coarse ETOPO 2022 base-depth grid.

The scanner previously used a constant 4,000 m depth prior, which is the main
source of height error.  This grid is a 0.25° extract of NOAA ETOPO 2022
(60 arcsec source) fetched over OPeNDAP and stored as a small npz.  It is a
base-depth prior, not a seamount model: it gives the surrounding seafloor, not
the edifice height.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .state import DATA_DIR


class DepthGrid:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "gebco" / "etopo_depth_025.npz")
        self.ok = False
        try:
            data = np.load(self.path)
            self.lat = data["lat"]
            self.lon = data["lon"]
            self.z = data["z"]
            self.dlat = float(self.lat[1] - self.lat[0])
            self.dlon = float(self.lon[1] - self.lon[0])
            self.ok = True
            print(f"[depth] loaded ETOPO 0.25° grid {self.z.shape}", flush=True)
        except Exception as exc:
            print(f"[depth] ETOPO grid not available: {exc!r}", flush=True)

    def depth_at(self, lat: float, lng: float) -> float | None:
        """Return ocean depth in metres (positive down), or None on land."""
        if not self.ok:
            return None
        iy = int(round((lat - float(self.lat[0])) / self.dlat))
        ix = int(round((lng - float(self.lon[0])) / self.dlon)) % self.z.shape[1]
        iy = max(0, min(iy, self.z.shape[0] - 1))
        z = float(self.z[iy, ix])
        if not np.isfinite(z) or z >= 0:
            return None
        return -z

    def base_depth(self, lat: float, lng: float, half_deg: float = 0.5) -> float | None:
        """Median ocean depth around the candidate (robust base-depth prior)."""
        if not self.ok:
            return None
        n = max(1, int(round(half_deg / abs(self.dlat))))
        iy = int(round((lat - float(self.lat[0])) / self.dlat))
        ix = int(round((lng - float(self.lon[0])) / self.dlon))
        ys = np.arange(max(0, iy - n), min(self.z.shape[0], iy + n + 1))
        xs = np.arange(ix - n, ix + n + 1) % self.z.shape[1]
        if ys.size == 0:
            return None
        block = self.z[np.ix_(ys, xs)]
        ocean = block[np.isfinite(block) & (block < 0)]
        if ocean.size == 0:
            return None
        return float(-np.median(ocean))

    def source(self) -> str:
        return "etopo2022_025" if self.ok else "depth_prior"
