"""Spatial matching for catalog and coverage queries.

The production system uses PostGIS GiST + H3/S2.  This module provides a small
in-memory reference implementation using a 3-D unit-sphere KD-tree, which is
antimeridian-safe and fast enough for ~10^5 points.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

EARTH_RADIUS_KM = 6371.0088


def _to_unit_sphere(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    lon = np.deg2rad(np.asarray(lon, dtype=float))
    lat = np.deg2rad(np.asarray(lat, dtype=float))
    x = np.cos(lat) * np.cos(lon)
    y = np.cos(lat) * np.sin(lon)
    z = np.sin(lat)
    return np.column_stack([x, y, z])


def _chord_to_km(chord: float) -> float:
    # chord = 2 sin(theta/2), theta = distance / R
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))


@dataclass
class NearestMatch:
    index: int
    distance_km: float


class CatalogIndex:
    """KD-tree index over catalog points."""

    def __init__(self, lon, lat):
        self.lon = np.asarray(lon, dtype=float)
        self.lat = np.asarray(lat, dtype=float)
        self.xyz = _to_unit_sphere(self.lon, self.lat)
        self.tree = cKDTree(self.xyz)

    def nearest(self, lon: float, lat: float) -> NearestMatch:
        _, idx = self.tree.query(_to_unit_sphere([lon], [lat])[0], k=1)
        chord = float(np.linalg.norm(self.xyz[idx] - _to_unit_sphere([lon], [lat])[0]))
        return NearestMatch(index=int(idx), distance_km=float(_chord_to_km(chord)))

    def within(self, lon: float, lat: float, radius_km: float) -> list[int]:
        # chord for the search radius
        theta = radius_km / EARTH_RADIUS_KM
        chord = 2.0 * np.sin(theta / 2.0)
        idxs = self.tree.query_ball_point(_to_unit_sphere([lon], [lat])[0], r=chord)
        return sorted(int(i) for i in idxs)


def haversine_km(lon1, lat1, lon2, lat2) -> np.ndarray:
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))
