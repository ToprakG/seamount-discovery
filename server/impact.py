"""Impact-layer context: submarine cables and marine protected areas.

Cables are loaded once from the TeleGeography GeoJSON and queried with a
Shapely STRtree.  WDPA is queried on demand only for emitted candidates (one
small bbox request per candidate), so it cannot slow the tile loop.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.ops import nearest_points
from shapely.strtree import STRtree

from seamount_pipeline.dedup import haversine_km

from .state import DATA_DIR


class CableLayer:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "cables" / "cable-geo.json")
        self.tree = None
        self.lines = []
        self.names = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            print(f"[impact] cable layer not available: {self.path}", flush=True)
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            lines = []
            names = []
            for feat in data.get("features", []):
                try:
                    geom = shape(feat.get("geometry"))
                    if geom.is_empty:
                        continue
                    lines.append(geom)
                    names.append((feat.get("properties") or {}).get("name") or "unnamed cable")
                except Exception:
                    continue
            self.lines = lines
            self.names = names
            self.tree = STRtree(lines) if lines else None
            print(f"[impact] loaded {len(lines):,} cable features", flush=True)
        except Exception as exc:
            print(f"[impact] cable load failed: {exc!r}", flush=True)

    def nearest(self, lat: float, lng: float) -> tuple[float | None, str | None]:
        if self.tree is None:
            return None, None
        pt = Point(lng, lat)
        try:
            idx = int(self.tree.nearest(pt))
            geom = self.lines[idx]
            p1, p2 = nearest_points(pt, geom)
            d = haversine_km(p1.x, p1.y, p2.x, p2.y)
            return float(d), self.names[idx]
        except Exception:
            return None, None


class MpaLayer:
    URL = "https://data-gis.unep-wcmc.org/server/rest/services/ProtectedSites/WDPA_Marine_and_Coastal/FeatureServer/1/query"

    def __init__(self):
        self.cache: dict[tuple[float, float], str | None] = {}

    def name(self, lat: float, lng: float) -> str | None:
        key = (round(lat * 4) / 4, round(lng * 4) / 4)
        if key in self.cache:
            return self.cache[key]
        d = 0.25
        params = {
            "where": "1=1",
            "geometry": f"{lng - d},{lat - d},{lng + d},{lat + d}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "NAME,desig",
            "returnGeometry": "false",
            "f": "json",
        }
        url = self.URL + "?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=3.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            feats = data.get("features") or []
            name = None
            if feats:
                attrs = feats[0].get("attributes") or {}
                name = attrs.get("NAME") or attrs.get("name") or "Marine protected area"
            self.cache[key] = name
            return name
        except Exception:
            self.cache[key] = None
            return None


class ImpactLayers:
    def __init__(self):
        self.cables = CableLayer()
        self.mpas = MpaLayer()

    def context(self, lat: float, lng: float) -> dict:
        distance, cable = self.cables.nearest(lat, lng)
        mpa = self.mpas.name(lat, lng)
        tags = []
        if mpa:
            tags.append(f"MPA: {mpa}")
        if distance is not None and distance <= 100:
            tags.append(f"{distance:.0f} km from {cable}")
        elif distance is not None:
            tags.append("no cable within 100 km")
        else:
            tags.append("cable layer unavailable")
        return {
            "text": " · ".join(tags),
            "mpa_name": mpa,
            "cable_distance_km": round(distance, 1) if distance is not None else None,
            "cable_name": cable,
        }
