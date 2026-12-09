"""Real SIO/Kim-Wessel catalog index for novelty filtering.

The SIO archive ships a plain-text ``all.xyhrdnc`` file:

    lon lat height_m radius_km base_depth_m name charted

This module loads it once and answers "is this candidate already cataloged?"
with a geodesic nearest-neighbour query and the height/depth consistency checks
used by the dedup agent.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from seamount_pipeline.dedup import CatalogIndex

from .state import DATA_DIR


@dataclass
class CatalogMatch:
    name: str
    distance_km: float
    height_m: float
    radius_km: float
    base_depth_m: float
    charted: bool


class SioCatalog:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "sio" / "all.xyhrdnc")
        self.index: CatalogIndex | None = None
        self.lon = np.empty(0)
        self.lat = np.empty(0)
        self.height = np.empty(0)
        self.radius = np.empty(0)
        self.depth = np.empty(0)
        self.names: list[str] = []
        self.charted: np.ndarray = np.empty(0, dtype=bool)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            print(f"[catalog] missing {self.path}; catalog dedup disabled", flush=True)
            return
        rows = []
        names = []
        charted = []
        with self.path.open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) < 7:
                    continue
                try:
                    lon, lat, height, radius, depth = map(float, parts[:5])
                except ValueError:
                    continue
                rows.append((lon, lat, height, radius, depth))
                names.append(parts[5])
                charted.append(parts[6] == "1")
        if not rows:
            print(f"[catalog] no rows in {self.path}; catalog dedup disabled", flush=True)
            return
        arr = np.asarray(rows, dtype=float)
        self.lon, self.lat, self.height, self.radius, self.depth = arr.T
        self.names = names
        self.charted = np.asarray(charted, dtype=bool)
        self.index = CatalogIndex(self.lon, self.lat)
        print(f"[catalog] loaded {len(self.lon):,} SIO/KW entries from {self.path.name}", flush=True)

    def nearest_distance_km(self, lon: float, lat: float) -> float | None:
        """Distance to the nearest SIO/KW entry, whether or not it is a match."""
        if self.index is None:
            return None
        try:
            return float(self.index.nearest(lon, lat).distance_km)
        except Exception:
            return None

    def match(self, lon: float, lat: float, height_m: float, radius_km: float) -> CatalogMatch | None:
        if self.index is None:
            return None
        nearest = self.index.nearest(lon, lat)
        idx = nearest.index
        cat_radius = float(self.radius[idx])
        # Match radius scales with both edifices; keep a 5 km floor and a 15 km cap.
        match_radius = min(15.0, max(5.0, 0.5 * (radius_km + cat_radius) + 2.0))
        if nearest.distance_km > match_radius:
            return None
        cat_height = float(self.height[idx])
        ratio = height_m / max(cat_height, 1.0)
        if not (0.5 <= ratio <= 2.0):
            return None
        return CatalogMatch(
            name=self.names[idx],
            distance_km=round(nearest.distance_km, 2),
            height_m=round(cat_height, 1),
            radius_km=round(cat_radius, 2),
            base_depth_m=round(float(self.depth[idx]), 1),
            charted=bool(self.charted[idx]),
        )
