"""Full catalog matching: SIO/KW + SDUST2026SM/SIO2023 (69,770 entries).

The live scanner previously matched only the 43,969-row SIO/KW file. The
combined census adds SDUST2026SM and is the difference between "not in SIO/KW"
and "not in any staged catalog".
"""

from __future__ import annotations

import json
from pathlib import Path

from seamount_pipeline.dedup import CatalogIndex

from .catalog import CatalogMatch, SioCatalog
from .state import DATA_DIR


class SdustCatalog:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "catalogs" / "sdust_seamounts.json")
        self.index: CatalogIndex | None = None
        self.lon = []
        self.lat = []
        self.height = []
        self.tid = []
        self.names = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            print(f"[catalog] missing {self.path}; SDUST matching disabled", flush=True)
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.lon = d["lon"]
            self.lat = d["lat"]
            self.height = d["height_m"]
            self.tid = d["tid"]
            self.names = d["name"]
            self.index = CatalogIndex(self.lon, self.lat)
            print(f"[catalog] loaded {len(self.lon):,} SDUST/SIO2023 entries", flush=True)
        except Exception as exc:
            print(f"[catalog] SDUST load failed: {exc!r}", flush=True)

    def match(self, lon: float, lat: float, height_m: float,
              radius_km: float, max_km: float = 10.0) -> CatalogMatch | None:
        if self.index is None:
            return None
        nearest = self.index.nearest(lon, lat)
        if nearest.distance_km > max_km:
            return None
        i = nearest.index
        cat_h = float(self.height[i] or 0.0)
        ratio = height_m / max(cat_h, 1.0)
        if not (0.4 <= ratio <= 2.5):
            return None
        tid = self.tid[i]
        return CatalogMatch(
            name=self.names[i] or f"SDUST-{i}",
            distance_km=round(float(nearest.distance_km), 2),
            height_m=round(cat_h, 1),
            radius_km=5.0,
            base_depth_m=0.0,
            charted=bool(isinstance(tid, int) and 10 <= tid <= 17),
        )

    def nearest_distance_km(self, lon: float, lat: float) -> float | None:
        if self.index is None:
            return None
        try:
            return float(self.index.nearest(lon, lat).distance_km)
        except Exception:
            return None


class FullCatalog:
    def __init__(self):
        self.sio = SioCatalog()
        self.sdust = SdustCatalog()

    def match(self, lon: float, lat: float, height_m: float,
              radius_km: float) -> CatalogMatch | None:
        a = self.sio.match(lon, lat, height_m, radius_km)
        b = self.sdust.match(lon, lat, height_m, radius_km)
        if a is None:
            return b
        if b is None:
            return a
        return a if a.distance_km <= b.distance_km else b

    def nearest_distance_km(self, lon: float, lat: float) -> float | None:
        a = self.sio.nearest_distance_km(lon, lat)
        b = self.sdust.nearest_distance_km(lon, lat)
        vals = [v for v in (a, b) if v is not None]
        return min(vals) if vals else None
