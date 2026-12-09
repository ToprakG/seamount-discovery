"""Programmatic sonar / TID verification.

Three public-coverage layers tell us whether a candidate circle has already
been surveyed:

* GMRT multibeam swath polygons (local shapefile);
* NCEI multibeam footprints (remote ArcGIS in live mode, local GeoJSON in batch);
* IHO DCDB industry multibeam tracklines (remote ArcGIS, buffered 1.5 km).

GEBCO TID is sampled at five points through the NCEI identify endpoint.  All
three polygon layers use the same 25-point coverage rule, so a candidate gets
the same answer in live and batch mode.

The result is deliberately tri-state:

* ``sonar_covered`` / ``direct_tid`` — hard reject: public sonar already saw it.
* ``no_public_sonar`` — no public footprint; still not proof that no ship passed.
* ``pending`` — the coverage layer did not answer.
"""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .state import DATA_DIR

try:
    import shapefile  # pyshp
    from shapely import prepare
    from shapely.geometry import Point, box, shape
    from shapely.strtree import STRtree
    from shapely.ops import unary_union
    HAS_SHAPELY = True
except ImportError:  # pragma: no cover
    HAS_SHAPELY = False

# Identify is the fragile endpoint; cap concurrent calls across all threads.
_TID_SEM = threading.Semaphore(8)


def _sample_circle(lat: float, lng: float, radius_km: float) -> list[tuple[float, float]]:
    """25 deterministic sample points inside the candidate circle.

    Sampling replaces polygon intersection: a full ``unary_union`` over every
    intersecting swath is the dominant cost of the batch verify. 25 points give
    4% resolution, which is finer than the 5% sonar cut-off.
    """
    r = max(0.01, radius_km / 111.0)
    coslat = max(0.2, math.cos(math.radians(lat)))
    pts = [(lat, lng)]
    for rr in (0.45, 0.8, 1.0):
        for k in range(8):
            a = 2.0 * math.pi * k / 8.0
            pts.append((lat + rr * r * math.cos(a), lng + rr * r * math.sin(a) / coslat))
    return pts


def _sampled_coverage(polys, lat: float, lng: float, radius_km: float,
                      tree=None) -> float:
    """Fraction of the 25 sample points covered by the polygon set.

    One shared algorithm for GMRT, NCEI and DCDB, live and batch, so the same
    candidate gets the same answer regardless of which process verifies it.
    """
    if not polys:
        return 0.0
    pts = _sample_circle(lat, lng, radius_km)
    hit = 0
    for la, lo in pts:
        p = Point(lo, la)
        indices = tree.query(p) if tree is not None else range(len(polys))
        for i in indices:
            if polys[int(i)].covers(p):
                hit += 1
                break
    return hit / len(pts)

try:
    import netCDF4
except ImportError:  # pragma: no cover
    netCDF4 = None


@dataclass
class Verification:
    tid_direct_fraction: float | None = None
    tid_indirect_fraction: float | None = None
    gmrt_coverage_fraction: float | None = None
    ncei_coverage_fraction: float | None = None
    dcdb_coverage_fraction: float | None = None
    csb_coverage_fraction: float | None = None
    sonar_coverage_fraction: float | None = None
    tid_status: str = "pending"
    sonar_status: str = "pending"
    status: str = "pending"
    radius_km: float | None = None
    layers: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "tid_direct_fraction": self.tid_direct_fraction,
            "tid_indirect_fraction": self.tid_indirect_fraction,
            "gmrt_coverage_fraction": self.gmrt_coverage_fraction,
            "ncei_coverage_fraction": self.ncei_coverage_fraction,
            "dcdb_coverage_fraction": self.dcdb_coverage_fraction,
            "csb_coverage_fraction": self.csb_coverage_fraction,
            "sonar_coverage_fraction": self.sonar_coverage_fraction,
            "tid_status": self.tid_status,
            "sonar_status": self.sonar_status,
            "status": self.status,
            "radius_km": self.radius_km,
            "layers": self.layers,
        }


class GmrtCoverage:
    """GMRT multibeam swath polygons with a Shapely STRtree."""

    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "gmrt" / "gmrt_swath_polygons.shp")
        self.tree = None
        self.polygons = []
        self._load()

    def _load(self) -> None:
        if not HAS_SHAPELY or not self.path.exists():
            print(f"[verify] GMRT swath polygons not available: {self.path}", flush=True)
            return
        try:
            reader = shapefile.Reader(str(self.path))
            polys = []
            for shp in reader.shapes():
                try:
                    geom = shape(shp.__geo_interface__)
                    if geom.is_empty:
                        continue
                    if not geom.is_valid:
                        geom = geom.buffer(0)
                    if not geom.is_empty:
                        polys.append(geom)
                except Exception:
                    continue
            self.polygons = polys
            self.tree = STRtree(polys) if polys else None
            for geom in polys:
                prepare(geom)
            print(f"[verify] loaded {len(polys):,} GMRT swath polygons", flush=True)
        except Exception as exc:
            print(f"[verify] GMRT load failed: {exc!r}", flush=True)
            self.tree = None

    def coverage_fraction(self, lat: float, lng: float, radius_km: float) -> float | None:
        if self.tree is None:
            return None
        return _sampled_coverage(self.polygons, lat, lng, radius_km, self.tree)


class GeoJsonCoverage:
    """Generic polygon coverage from a GeoJSON FeatureCollection."""

    def __init__(self, path: Path, simplify: float = 0.0):
        self.path = path
        self.simplify = simplify
        self.tree = None
        self.polygons = []
        self._load()

    def _load(self) -> None:
        if not HAS_SHAPELY or not self.path.exists():
            print(f"[verify] coverage not available: {self.path}", flush=True)
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            polys = []
            for feat in data.get("features", []):
                try:
                    geom = shape(feat.get("geometry"))
                    if geom.is_empty:
                        continue
                    if not geom.is_valid:
                        geom = geom.buffer(0)
                    if self.simplify:
                        geom = geom.simplify(self.simplify)
                    if not geom.is_empty:
                        polys.append(geom)
                except Exception:
                    continue
            self.polygons = polys
            self.tree = STRtree(polys) if polys else None
            for geom in polys:
                prepare(geom)
            print(f"[verify] loaded {len(polys):,} coverage polygons from {self.path.name}", flush=True)
        except Exception as exc:
            print(f"[verify] coverage load failed {self.path}: {exc!r}", flush=True)
            self.tree = None

    def coverage_fraction(self, lat: float, lng: float, radius_km: float) -> float | None:
        if self.tree is None:
            return None
        return _sampled_coverage(self.polygons, lat, lng, radius_km, self.tree)


class NceiFootprints:
    """On-demand NCEI multibeam footprint query.

    Loading the full 3,885-polygon GeoJSON costs ~500 MB of Shapely memory on
    this host, so we query a small bbox per emitted candidate instead and cache
    the coverage fraction by 0.05-degree cell.
    """

    URL = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_footprints/MapServer/0/query"

    def __init__(self):
        self.cache: dict[tuple[float, float], float | None] = {}

    def coverage_fraction(self, lat: float, lng: float, radius_km: float) -> float | None:
        key = (round(lat / 0.05), round(lng / 0.05))
        if key in self.cache:
            return self.cache[key]
        d = max(0.02, radius_km / 111.0)
        params = {
            "where": "1=1",
            "geometry": f"{lng - d},{lat - d},{lng + d},{lat + d}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "NCEI_ID",
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "geojson",
        }
        url = self.URL + "?" + urllib.parse.urlencode(params)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.1)"})
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            feats = data.get("features") or []
            if not feats:
                self.cache[key] = 0.0
                return 0.0
            polys = []
            for feat in feats:
                try:
                    geom = shape(feat.get("geometry"))
                    if not geom.is_empty:
                        polys.append(geom.buffer(0) if not geom.is_valid else geom)
                except Exception:
                    continue
            frac = _sampled_coverage(polys, lat, lng, radius_km)
            self.cache[key] = frac
            return frac
        except Exception:
            self.cache[key] = None
            return None


CACHE_VERSION = "2026-12-05d"


class VerificationCache:
    """Append-only JSONL cache for repeat verification.

    Batch resume, the live probe and the scanner all share the same file, so a
    coordinate verified once is not re-queried unless the layer version changes.
    """

    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "verification_cache.jsonl")
        self.data: dict[str, dict] = {}
        self.lock = threading.Lock()
        if not self.path.exists():
            return
        try:
            with self.path.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    key = row.pop("_key", None)
                    if key:
                        self.data[key] = row
        except OSError:
            pass

    def get(self, key: str) -> dict | None:
        with self.lock:
            return self.data.get(key)

    def put(self, key: str, payload: dict) -> None:
        with self.lock:
            self.data[key] = payload
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"_key": key, **payload}, separators=(",", ":")) + "\n")
            except OSError:
                pass


class ArcGisTracklines:
    """Buffered ArcGIS trackline coverage (DCDB multibeam, CSB single-beam)."""

    NAME = "tracklines"
    URL = ""
    HALF_WIDTH_KM = 1.5

    def __init__(self, half_width_km: float | None = None, timeout: float = 3.0):
        self.half_width_km = self.HALF_WIDTH_KM if half_width_km is None else half_width_km
        self.timeout = timeout
        self.cache: dict[tuple, float | None] = {}
        self.last_status = "unavailable"

    def coverage_fraction(self, lat: float, lng: float, radius_km: float) -> float | None:
        key = (round(lat / 0.05), round(lng / 0.05), round(radius_km, 1))
        if key in self.cache:
            return self.cache[key]
        d = max(0.02, radius_km / 111.0)
        # Only the buffer width matters outside the circle; a larger pad pulls
        # entire survey lines and makes the service time out.
        pad = d + self.half_width_km / 111.0
        params = {
            "where": "1=1",
            "geometry": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "OBJECTID",
            "returnGeometry": "true",
            "outSR": "4326",
            "geometryPrecision": "3",
            "maxAllowableOffset": "0.01",
            "resultRecordCount": "500",
            "f": "geojson",
        }
        url = self.URL + "?" + urllib.parse.urlencode(params)
        data = None
        for _ in range(2):
            try:
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.1)",
                        "Accept": "application/json, application/geo+json",
                    },
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                break
            except Exception:
                data = None
                time.sleep(0.2)
        if data is None:
            self.cache[key] = None
            self.last_status = "error"
            return None

        self.last_status = "ok"
        feats = data.get("features") or []
        if not feats:
            self.cache[key] = 0.0
            return 0.0

        clip = box(lng - pad, lat - pad, lng + pad, lat + pad)
        half = self.half_width_km / 111.0
        polys = []
        for feat in feats:
            try:
                geom = shape(feat.get("geometry"))
                if geom.is_empty:
                    continue
                geom = geom.intersection(clip)
                if geom.is_empty:
                    continue
                buffered = geom.buffer(half, resolution=4)
                if not buffered.is_empty:
                    polys.append(buffered)
            except Exception:
                continue
        if not polys:
            self.cache[key] = 0.0
            return 0.0
        # Tracks are 1-D: 25 point samples almost never hit a 0.5-3 km swath,
        # so use the buffered area intersection instead.
        circle = Point(lng, lat).buffer(max(0.01, radius_km / 111.0), resolution=16)
        merged = unary_union(polys)
        frac = float(max(0.0, min(1.0, circle.intersection(merged).area / circle.area)))
        self.cache[key] = frac
        return frac


class DcdbTracklines(ArcGisTracklines):
    """IHO DCDB multibeam tracklines (``multibeam_datasets`` layer 2)."""

    NAME = "dcdb"
    URL = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_datasets/MapServer/2/query"
    HALF_WIDTH_KM = 1.5


class CsbTracklines(ArcGisTracklines):
    """IHO crowdsourced bathymetry tracklines (``csb`` layer 1).

    Single-beam/underway data, so the buffer is narrow (0.25 km) rather than a
    multibeam swath.  It still proves a vessel passed with a depth sensor.
    """

    NAME = "csb"
    URL = "https://gis.ngdc.noaa.gov/arcgis/rest/services/csb/MapServer/1/query"
    HALF_WIDTH_KM = 0.25


class NceiTid:
    """Point-sampled GEBCO TID through the NCEI ArcGIS identify endpoint.

    The vector TID download is currently blocked at CEDA (HTTP 500), but the
    NCEI IHO/GEBCO_TID MapServer exposes the GEBCO_2024 TID raster.  We sample
    the candidate centre plus four points at half the candidate radius (5
    points) and report a real direct/indirect fraction.
    """

    URL = "https://gis.ngdc.noaa.gov/arcgis/rest/services/IHO/GEBCO_TID/MapServer/identify"

    def __init__(self):
        self.cache: dict[tuple[float, float], int | None] = {}
        self.last_error: str | None = None

    def _value(self, lat: float, lng: float, timeout: float = 3.0,
               force: bool = False) -> int | None:
        key = (round(lat, 3), round(lng, 3))
        if key in self.cache and not force:
            return self.cache[key]
        d = 1.0
        params = {
            "geometry": f"{lng:.5f},{lat:.5f}",
            "geometryType": "esriGeometryPoint",
            "sr": "4326",
            "layers": "all",
            "tolerance": "2",
            "mapExtent": f"{lng - d},{lat - d},{lng + d},{lat + d}",
            "imageDisplay": "400,400,96",
            "returnGeometry": "false",
            "f": "json",
        }
        url = self.URL + "?" + urllib.parse.urlencode(params)
        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.1)",
                        "Accept": "application/json",
                    },
                )
                with _TID_SEM:
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                results = data.get("results") or []
                if results:
                    attrs = results[0].get("attributes") or {}
                    raw = None
                    for k, v in attrs.items():
                        if "pixel" in k.lower() or "value" in k.lower():
                            raw = v
                            break
                    val = int(float(raw)) if raw is not None else None
                    self.cache[key] = val
                    return val
            except Exception as exc:
                self.last_error = repr(exc)
            time.sleep(0.2)
        self.cache[key] = None
        return None

    def fractions(self, lat: float, lng: float, radius_km: float) -> tuple[float | None, float | None]:
        r = max(0.02, radius_km / 111.0 / 2.0)
        coslat = max(0.2, math.cos(math.radians(lat)))
        points = [
            (lat, lng),
            (lat + r, lng),
            (lat - r, lng),
            (lat, lng + r / coslat),
            (lat, lng - r / coslat),
        ]
        with ThreadPoolExecutor(max_workers=len(points)) as pool:
            vals = list(pool.map(lambda p: self._value(p[0], p[1]), points))
        vals = [v for v in vals if v is not None]
        if not vals:
            # Under scanner CPU load the five parallel calls can all time out;
            # retry the centre with a longer budget before reporting "pending".
            centre = self._value(lat, lng, timeout=4.5, force=True)
            if centre is not None:
                vals = [centre]
        if not vals:
            print(
                f"[tid] no answer {lat:.3f},{lng:.3f} radius={radius_km:.1f} "
                f"last={getattr(self, 'last_error', None)}",
                flush=True,
            )
            return None, None
        direct = sum(1 for v in vals if 10 <= v <= 17) / len(vals)
        indirect = sum(1 for v in vals if 40 <= v <= 46) / len(vals)
        return float(direct), float(indirect)


class TidGrid:
    """GEBCO TID grid (optional)."""

    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "gebco" / "gebco_2026_tid.nc")
        self.var = None
        self.lat = None
        self.lon = None
        self.lat_first = True
        self._load()

    def _load(self) -> None:
        if netCDF4 is None or not self.path.exists():
            print(f"[verify] GEBCO TID not available: {self.path}", flush=True)
            return
        try:
            ds = netCDF4.Dataset(self.path)
            self.ds = ds
            for name, var in ds.variables.items():
                if len(var.shape) == 2 and max(var.shape) > 20000 and min(var.shape) > 8000:
                    self.var = var
                    self.lat = ds.variables.get("lat")
                    self.lon = ds.variables.get("lon")
                    self.lat_first = "lat" in var.dimensions[0].lower() or var.shape[0] < var.shape[1]
                    print(f"[verify] loaded GEBCO TID {name} {var.shape}", flush=True)
                    return
        except Exception as exc:
            print(f"[verify] TID load failed: {exc!r}", flush=True)

    def fractions(self, lat: float, lng: float, radius_km: float) -> tuple[float | None, float | None]:
        if self.var is None or self.lat is None or self.lon is None:
            return None, None
        try:
            lat0 = float(self.lat[0])
            lon0 = float(self.lon[0])
            pix = 1.0 / 240.0
            dlat = max(0.02, radius_km / 111.0)
            dlon = max(0.02, radius_km / (111.0 * max(0.2, np.cos(np.radians(lat)))))
            r0 = int(round((lat - dlat - lat0) / pix))
            r1 = int(round((lat + dlat - lat0) / pix))
            c0 = int(round((lng - dlon - lon0) / pix))
            c1 = int(round((lng + dlon - lon0) / pix))
            h, w = self.var.shape if self.lat_first else (self.var.shape[1], self.var.shape[0])
            r0 = max(0, min(r0, h - 2)); r1 = max(r0 + 1, min(r1, h))
            c0 = max(0, min(c0, w - 2)); c1 = max(c0 + 1, min(c1, w))
            if self.lat_first:
                arr = np.asarray(self.var[r0:r1, c0:c1])
            else:
                arr = np.asarray(self.var[c0:c1, r0:r1]).T
            arr = np.asarray(arr)
            if arr.size == 0:
                return None, None
            direct = np.isin(arr, np.arange(10, 18)).mean()
            indirect = np.isin(arr, np.arange(40, 47)).mean()
            return float(direct), float(indirect)
        except Exception:
            return None, None


class Verifier:
    def __init__(self, use_tid: bool = True, local_sonar: bool = False,
                 use_dcdb: bool = True, use_cache: bool = True,
                 use_csb: bool = True):
        self.gmrt = GmrtCoverage()
        if local_sonar:
            # Batch/offline mode: one-time load beats 800 HTTP round-trips.
            self.ncei = GeoJsonCoverage(DATA_DIR / "ncei" / "footprints.geojson", simplify=0.01)
        else:
            self.ncei = NceiFootprints()
        self.dcdb = DcdbTracklines() if use_dcdb else None
        self.csb = CsbTracklines() if use_csb else None
        self.use_tid = use_tid
        self.tid = TidGrid() if use_tid else None
        self.ncei_tid = NceiTid() if use_tid else None
        self.cache = VerificationCache() if use_cache else None

    def nearest_track_km(self, lat: float, lng: float) -> float | None:
        """Nearest GMRT swath distance in km (for the real confidence input)."""
        if self.gmrt.tree is None:
            return None
        try:
            p = Point(lng, lat)
            i = int(self.gmrt.tree.nearest(p))
            return float(self.gmrt.polygons[i].distance(p) * 111.0)
        except Exception:
            return None

    def describe_layers(self, radius_km: float | None = None) -> dict:
        ncei_mode = "local_geojson" if isinstance(self.ncei, GeoJsonCoverage) else "remote_arcgis"
        return {
            "radius_km": None if radius_km is None else round(float(radius_km), 2),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "gmrt": {
                "source": "gmrt_swath_polygons.shp",
                "polygons": len(self.gmrt.polygons),
                "sampling": "25pt",
            },
            "ncei": {
                "source": ncei_mode,
                "polygons": len(getattr(self.ncei, "polygons", [])) or None,
                "sampling": "25pt",
            },
            "dcdb": {
                "source": "multibeam_datasets/MapServer/2",
                "half_width_km": self.dcdb.half_width_km if self.dcdb else None,
                "status": self.dcdb.last_status if self.dcdb else "disabled",
            },
            "csb": {
                "source": "csb/MapServer/1",
                "half_width_km": self.csb.half_width_km if self.csb else None,
                "status": self.csb.last_status if self.csb else "disabled",
            },
            "tid": {
                "source": "local_grid" if (self.tid and self.tid.var is not None) else "ncei_identify",
                "points": 5,
            },
        }

    def verify(self, lat: float, lng: float, radius_km: float) -> Verification:
        cache_key = f"{CACHE_VERSION}|{lat:.3f}|{lng:.3f}|{radius_km:.1f}"
        if self.cache is not None:
            hit = self.cache.get(cache_key)
            if hit is not None:
                try:
                    return Verification(**hit)
                except TypeError:
                    pass

        # TID is queried first: it is the cheapest layer and the one most
        # sensitive to contention from the heavier ArcGIS coverage calls.
        direct, indirect = (None, None)
        if self.use_tid and self.tid is not None and self.ncei_tid is not None:
            direct, indirect = self.tid.fractions(lat, lng, radius_km)
            if direct is None:
                direct, indirect = self.ncei_tid.fractions(lat, lng, radius_km)

        gmrt = self.gmrt.coverage_fraction(lat, lng, radius_km)
        ncei = self.ncei.coverage_fraction(lat, lng, radius_km)
        dcdb = self.dcdb.coverage_fraction(lat, lng, radius_km) if self.dcdb else None
        csb = self.csb.coverage_fraction(lat, lng, radius_km) if self.csb else None
        vals = [v for v in (gmrt, ncei, dcdb, csb) if v is not None]
        sonar = None
        if vals:
            miss = 1.0
            for v in vals:
                miss *= 1.0 - v
            sonar = 1.0 - miss

        tid_status = "pending" if direct is None else (
            "direct" if direct >= 0.05 else ("partial" if direct > 0 else "indirect")
        )
        if sonar is None:
            sonar_status = "pending"
        elif sonar >= 0.05:
            sonar_status = "covered"
        else:
            sonar_status = "no_public_sonar"

        if tid_status == "direct":
            status = "direct_tid"
        elif sonar_status == "covered":
            status = "sonar_covered"
        elif tid_status == "pending" and sonar_status == "pending":
            status = "pending"
        elif tid_status == "indirect" or sonar_status == "no_public_sonar":
            status = "no_public_sonar"
        else:
            status = "partial"

        v = Verification(
            tid_direct_fraction=round(direct, 4) if direct is not None else None,
            tid_indirect_fraction=round(indirect, 4) if indirect is not None else None,
            gmrt_coverage_fraction=round(gmrt, 4) if gmrt is not None else None,
            ncei_coverage_fraction=round(ncei, 4) if ncei is not None else None,
            dcdb_coverage_fraction=round(dcdb, 4) if dcdb is not None else None,
            csb_coverage_fraction=round(csb, 4) if csb is not None else None,
            sonar_coverage_fraction=round(sonar, 4) if sonar is not None else None,
            tid_status=tid_status,
            sonar_status=sonar_status,
            status=status,
            radius_km=round(float(radius_km), 2),
            layers=self.describe_layers(radius_km),
        )
        if self.cache is not None and status != "pending":
            self.cache.put(cache_key, v.as_dict())
        return v
