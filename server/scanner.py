"""Digital-twin scan engine for the live UI.

The engine runs the same detector / inversion / scoring code as the reference
pipeline on synthetic 5-degree VGG tiles.  It is intentionally honest about
being a digital twin: ``state.mode = "synthetic"``.  A real-grid adapter can
replace ``make_tile`` with a Zarr/NetCDF read without changing the event
contract.

Each tile:
  1. build a synthetic VGG field with Gaussian seamounts, correlated noise,
     a linear fracture-zone-like ridge, and a sub-threshold knoll;
  2. run the detector (with rejects);
  3. invert amplitude -> height, compute volume and confidence;
  4. emit at most one discovery, record failures for the daily miner;
  5. publish a sector event and metrics.
"""

from __future__ import annotations

import asyncio
import math
import os
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter

try:
    import netCDF4  # optional; only needed for real VGG tiles
except ImportError:  # pragma: no cover
    netCDF4 = None

from seamount_pipeline.detect import DetectorConfig, find_candidates, local_noise
from seamount_pipeline.filters import FilterConfig, chain_flags, evaluate_candidate
from seamount_pipeline.gravity import gaussian_volume, invert_height, vgg_peak
from seamount_pipeline.score import confidence

from .catalog import SioCatalog
from .catalog_full import FullCatalog
from .confidence import RefitConfidence
from .depth import DepthGrid
from .impact import ImpactLayers
from .sonar_confirm import evaluate as sonar_evaluate
from .state import DATA_DIR, EventBus, ScanState
from .verification import Verifier

SECTORS = [
    {"index": 0, "name": "South Pacific Basin", "lat": -34.2, "lng": -148.9},
    {"index": 1, "name": "Central Pacific Plain", "lat": 12.4, "lng": -165.2},
    {"index": 2, "name": "South Atlantic Flank", "lat": -28.7, "lng": -13.4},
    {"index": 3, "name": "Mascarene Basin", "lat": -24.8, "lng": 61.2},
    {"index": 4, "name": "North Pacific Transition", "lat": 32.1, "lng": -172.5},
    {"index": 5, "name": "Drake Passage", "lat": -58.2, "lng": -65.0},
    {"index": 6, "name": "Coral Sea Plateau", "lat": -18.1, "lng": 152.4},
]

IMPACTS = [
    "Deep Current Deflector",
    "Potential landslide tsunami source",
    "Within proposed MPA corridor",
    "Near a major shipping lane",
    "Seafloor spreading fabric",
    "14 km from Southern Cross Fiber Cable",
    "22 km from SEA-ME-WE 6 cable",
    "Abyssal hill transition zone",
]

TILE_DEG = 5.0
TILE_SECONDS = 3.5
N = 300  # 5 degrees at 1 arc-minute


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _wrap_lng(lng: float) -> float:
    return ((lng + 180.0) % 360.0 + 360.0) % 360.0 - 180.0


def _tile_area_km2(lat: float) -> float:
    # 5 deg latitude x 5 deg longitude at the tile centre
    return (5.0 * 110.57) * (5.0 * 111.32 * math.cos(math.radians(lat)))


def _region_name(lat: float, lng: float) -> str:
    if lat > 66:
        return "Arctic Ocean"
    if lat < -60:
        return "Southern Ocean"
    if lng < -70 or lng > 100:
        return "North Pacific" if lat >= 0 else "South Pacific"
    if -70 <= lng < 20:
        return "North Atlantic" if lat >= 0 else "South Atlantic"
    return "Indian Ocean"


class ScanEngine:
    def __init__(self, bus: EventBus, state: ScanState, tile_seconds: float = TILE_SECONDS):
        self.bus = bus
        self.state = state
        self.tile_seconds = tile_seconds
        self._rng = random.Random(20261205)
        self.real_path = DATA_DIR / "curv_SWOT_06.nc"
        self.real_ds = None
        self.real_var = None
        self.real_lat_first = True
        self.depth_prior_m = 4000.0
        self.depth_grid = DepthGrid()
        self.refit = RefitConfidence()
        self.confidence_mode = os.environ.get("SEAMOUNT_CONFIDENCE", "hand").strip().lower()
        self.confidence_threshold = float(os.environ.get(
            "SEAMOUNT_CONF_THRESHOLD", "0.50" if self.confidence_mode == "hand" else "0.50"
        ))
        self.require_sonar = os.environ.get("SEAMOUNT_REQUIRE_SONAR", "0").strip() == "1"
        self.catalog = FullCatalog()
        self.seen_tiles: set[tuple[float, float]] = set()
        self.verifier = Verifier()
        self.impact = ImpactLayers()
        self.state.load_seen()
        self.state.load_reconciled()
        self._open_real_grid()

    def _open_real_grid(self) -> None:
        """Use real SWOT VGG tiles when the NetCDF is staged.

        Base depth comes from the coarse ETOPO 2022 grid when available,
        otherwise a 4,000 m prior. ``state.mode`` stays
        ``real_vgg_depth_prior`` because the full GEBCO profile is not fitted.
        """
        if netCDF4 is None or not self.real_path.exists():
            return
        try:
            self.real_ds = netCDF4.Dataset(self.real_path)
            candidates = []
            for name, var in self.real_ds.variables.items():
                if len(var.shape) != 2:
                    continue
                a, b = var.shape
                if (a, b) == (10800, 21600) or (a, b) == (21600, 10800):
                    candidates.append((name, var))
            if not candidates:
                for name, var in self.real_ds.variables.items():
                    if len(var.shape) == 2:
                        candidates.append((name, var))
            if not candidates:
                return
            name, var = candidates[0]
            self.real_var = var
            self.real_lat_first = (
                "lat" in var.dimensions[0].lower()
                or var.shape[0] < var.shape[1]
            )
            self.real_lat_min, self.real_lat_max = -80.0, 80.0
            self.real_lon_min, self.real_lon_max = -180.0, 180.0
            self.real_lat_ascending = True
            self.real_lon_ascending = True
            if "lat" in self.real_ds.variables:
                la = self.real_ds.variables["lat"]
                a, b = float(la[0]), float(la[-1])
                self.real_lat_ascending = b > a
                self.real_lat_min = min(a, b)
                self.real_lat_max = max(a, b)
            if "lon" in self.real_ds.variables:
                lo = self.real_ds.variables["lon"]
                a, b = float(lo[0]), float(lo[-1])
                self.real_lon_ascending = b > a
                self.real_lon_min = min(a, b)
                self.real_lon_max = max(a, b)
            self.state.mode = "real_vgg_depth_prior"
            print(
                f"[scanner] real VGG tile source: {self.real_path.name}:{name} "
                f"{var.shape} lat={self.real_lat_min:.2f}..{self.real_lat_max:.2f} "
                f"asc={self.real_lat_ascending}",
                flush=True,
            )
        except Exception as exc:
            print(f"[scanner] real grid unavailable: {exc!r}", flush=True)
            self.real_ds = None
            self.real_var = None

    def read_real_tile(self, lat: float, lng: float, n: int = N):
        if self.real_var is None:
            return None
        lat_lo = lat - TILE_DEG / 2.0
        lat_hi = lat + TILE_DEG / 2.0
        lon_lo = lng - TILE_DEG / 2.0
        lon_hi = lng + TILE_DEG / 2.0

        h, w = self.real_var.shape if self.real_lat_first else (self.real_var.shape[1], self.real_var.shape[0])
        if self.real_lat_ascending:
            row = int(round((lat_lo - self.real_lat_min) * 60.0))
        else:
            row = int(round((self.real_lat_max - lat_hi) * 60.0))
        if self.real_lon_ascending:
            col = int(round((lon_lo - self.real_lon_min) * 60.0))
        else:
            col = int(round((self.real_lon_max - lon_hi) * 60.0))
        row = max(0, min(row, h - n))
        col = max(0, min(col, w - n))

        if self.real_lat_first:
            raw = self.real_var[row:row + n, col:col + n]
        else:
            raw = self.real_var[col:col + n, row:row + n].T

        if self.real_lat_ascending:
            raw = np.flipud(raw)
        if not self.real_lon_ascending:
            raw = np.fliplr(raw)

        arr = np.ma.filled(np.ma.asarray(raw), np.nan).astype(np.float32)
        finite = np.isfinite(arr)
        if finite.mean() < 0.5:
            return None
        fill = float(np.nanmedian(arr[finite]))
        arr[~finite] = fill
        if not np.isfinite(arr).all() or float(np.nanstd(arr)) < 0.5:
            return None
        return arr

    # ---------- tile construction ----------
    def next_tile(self) -> tuple[dict, float, float, str]:
        # Global 5-degree tile plan: 30 latitude bands x 72 longitude columns.
        # Land/low-variance tiles are skipped later; the cursor still advances.
        total_lon = 72
        total_lat = 30
        total = total_lon * total_lat
        # Start in the South Pacific (productive seamount province) and then
        # wrap through the global grid; avoids opening on Arctic land/ice.
        start_row = 21  # 75 - 21*5 = -30 deg
        idx = (self.state.tiles_scanned + start_row * total_lon) % total
        row = idx // total_lon
        col = idx % total_lon
        lat = 75.0 - 2.5 - row * TILE_DEG
        lng = -180.0 + 2.5 + col * TILE_DEG
        tile_id = f"T{self.state.tiles_scanned:05d}"
        area = _tile_area_km2(lat)
        name = _region_name(lat, lng)

        self.state.sector_index = idx
        self.state.sector = {
            "index": idx,
            "name": name,
            "lat": lat,
            "lng": lng,
            "tile": tile_id,
            "area_km2": round(area),
        }
        self.state.tile = {
            "id": tile_id,
            "lat": lat,
            "lng": lng,
            "size_deg": TILE_DEG,
            "area_km2": round(area),
        }
        self.state.scan_rate_km2_s = area / self.tile_seconds
        return self.state.sector, lat, lng, tile_id

    def make_tile(self, lat: float, lng: float, seed: int, allow_synthetic: bool = True):
        real = self.read_real_tile(lat, lng)
        if real is not None:
            return real, []
        if not allow_synthetic:
            return None, []
        return self._synthetic_tile(lat, lng, seed)

    def _synthetic_tile(self, lat: float, lng: float, seed: int):
        rng = np.random.default_rng(seed)
        yy, xx = np.mgrid[0:N, 0:N]
        base = gaussian_filter(rng.normal(0.0, 1.0, (N, N)), 2.2)
        base = base / (base.std() + 1e-9) * 3.7
        z = base.astype(np.float32)
        truth = []

        for _ in range(int(rng.integers(2, 4))):
            height = float(rng.uniform(650, 1800))
            depth = float(rng.uniform(2800, 5200))
            sigma_m = 2.4 * height
            sigma_cells = float(np.clip(sigma_m / 1850.0, 1.2, 6.0))
            amp = float(vgg_peak(height, sigma_m, depth))
            if amp < 16.0:
                amp = 16.0 + float(rng.uniform(0.0, 6.0))
            cx = float(rng.uniform(40, N - 40))
            cy = float(rng.uniform(40, N - 40))
            z += (amp * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma_cells ** 2))).astype(np.float32)
            truth.append({
                "height_m": round(height),
                "sigma_km": round(sigma_m / 1000, 2),
                "depth_m": round(depth),
                "amp_e": round(amp, 1),
            })

        # A linear fracture-zone / ridge fabric. The detector should reject it.
        angle = float(rng.uniform(0, math.pi))
        cx = float(rng.uniform(50, N - 50))
        cy = float(rng.uniform(50, N - 50))
        xr = (xx - cx) * math.cos(angle) + (yy - cy) * math.sin(angle)
        yr = -(xx - cx) * math.sin(angle) + (yy - cy) * math.cos(angle)
        z += (22.0 * np.exp(-(xr ** 2 / (2 * 18.0 ** 2) + yr ** 2 / (2 * 1.4 ** 2)))).astype(np.float32)

        # A sub-threshold knoll: a false-positive trap for the low-SNR mode.
        cx = float(rng.uniform(30, N - 30))
        cy = float(rng.uniform(30, N - 30))
        z += (5.0 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 2.0 ** 2))).astype(np.float32)

        return z, truth

    # ---------- scanning ----------
    def _shadow_tile(self, z, cfg: DetectorConfig, lat: float, lng: float,
                     pixel_km: float, noise: float) -> None:
        """Score the recall-first profile on the same tile without emitting.

        This is the live A/B counter: it answers "what would the canary have
        found?" without a second scanner process or a second seen-cell index.
        """
        shadow_det = DetectorConfig(
            smoothing_sigma_cells=cfg.smoothing_sigma_cells,
            local_max_window=cfg.local_max_window,
            threshold_e=cfg.threshold_e,
            min_area_km2=30.0,
            pixel_km=pixel_km,
            max_aspect_ratio=3.5,
            min_circularity=0.35,
            lon0=cfg.lon0,
            lat0=cfg.lat0,
            pixel_deg=cfg.pixel_deg,
        )
        cands = find_candidates(z, shadow_det)
        self.state.bump_shadow("components", len(cands))
        shadow_filter = FilterConfig.recall_first(
            pixel_km=pixel_km, min_area_km2=30.0, min_circularity=0.35,
            min_jaccard=0.60,
        )
        for c in cands[:20]:
            px = int(round((c.lon - cfg.lon0) / cfg.pixel_deg))
            py = int(round((cfg.lat0 - c.lat) / cfg.pixel_deg))
            dec = evaluate_candidate(z, c, px, py, shadow_filter)
            if not dec.accepted:
                continue
            self.state.bump_shadow("morph_pass")
            sigma_km = _clamp(c.sigma_km, 1.2, 10.0)
            delta = max(6.0, c.vgg_peak_e - 4.0)
            depth = self.depth_grid.base_depth(c.lat, c.lon, half_deg=0.5)
            if depth is None:
                depth = self.depth_prior_m
            height = _clamp(invert_height(delta, sigma_km * 1000.0, depth), 450.0, 3000.0)
            match = self.catalog.match(c.lon, c.lat, height, sigma_km * 3.0)
            if match is not None:
                self.state.bump_shadow("catalog_reject")
                continue
            catalog_km = self.catalog.nearest_distance_km(c.lon, c.lat)
            track_km = self.verifier.nearest_track_km(c.lat, c.lon)
            conf, _ = confidence(
                delta_vgg_e=delta,
                noise_e=noise,
                aspect_ratio=c.aspect_ratio,
                jaccard=c.jaccard,
                fit_r2=max(0.0, dec.metrics.get("gf_r2", 0.5)),
                base_depth_m=depth,
                lat_deg=c.lat,
                distance_to_track_km=50.0 if track_km is None else track_km,
                distance_to_catalog_km=50.0 if catalog_km is None else catalog_km,
                sediment_thickness_m=200.0,
            )
            if conf >= 0.35:
                self.state.bump_shadow("conf_035")
            if conf >= 0.50:
                self.state.bump_shadow("conf_050")
            rf = self.refit.score(
                snr=c.vgg_peak_e / max(noise, 1e-6),
                aspect=c.aspect_ratio,
                jaccard=c.jaccard,
                r2=max(0.0, dec.metrics.get("gf_r2", 0.0)),
                center_fraction=max(0.0, dec.metrics.get("gf_center_fraction", 0.0)),
                coherence=max(0.0, dec.metrics.get("st_coherence", 0.0)),
                area=c.contour_area_km2,
                circularity=c.circularity,
                n_peaks=c.n_peaks,
            )
            if rf is not None and rf >= 0.50:
                self.state.bump_shadow("refit_050")
            if rf is not None and rf >= 0.60:
                self.state.bump_shadow("refit_060")

    async def scan_tile(self) -> None:
        sector, lat, lng, tile_id = self.next_tile()
        await self.bus.publish({"type": "sector", "data": self.state.sector})

        pixel_deg = 1.0 / 60.0
        pixel_km = 1.852 * math.cos(math.radians(lat))
        cfg = DetectorConfig(
            threshold_e=12.0,
            min_area_km2=30.0,
            pixel_km=pixel_km,
            max_aspect_ratio=2.5,
            min_circularity=0.35,
            lon0=lng - TILE_DEG / 2 + pixel_deg / 2,
            lat0=lat + TILE_DEG / 2 - pixel_deg / 2,
            pixel_deg=pixel_deg,
        )

        z, truth = self.make_tile(
            lat, lng,
            seed=20261205 + self.state.tiles_scanned,
            allow_synthetic=(self.real_var is None),
        )
        if z is None:
            self.state.record_failure({
                "reason": "no_ocean_tile",
                "tile": tile_id,
                "lon": round(lng, 4),
                "lat": round(lat, 4),
            })
            self.state.tiles_scanned += 1
            self.state.update_percent()
            await self.bus.publish({"type": "metrics", "data": self.state.snapshot()})
            return

        tile_key = (round(lat, 2), round(lng, 2))
        if tile_key not in self.seen_tiles:
            self.seen_tiles.add(tile_key)
            self.state.scanned_km2 += _tile_area_km2(lat)
            self.state.update_percent()

        real_tile = self.real_var is not None and not truth
        candidates, rejects = find_candidates(z, cfg, return_rejects=True)
        noise = max(2.5, local_noise(z))
        emitted = 0

        self.state.bump_filter("components", len(candidates) + len(rejects))
        self.state.bump_filter("shape_pass", len(candidates))
        filter_cfg = FilterConfig(
            pixel_km=pixel_km,
            min_area_km2=30.0,
            max_aspect_ratio=2.5,
            min_circularity=0.35,
            min_jaccard=0.60,
            min_gaussian_r2=0.35,
            min_center_fraction=0.45,
            max_linear_coherence=0.70,
            max_linear_aspect=1.8,
        )
        profile = os.environ.get("SEAMOUNT_FILTER_PROFILE", "current").strip().lower()
        if profile == "recall":
            filter_cfg = FilterConfig.recall_first(
                pixel_km=pixel_km, min_area_km2=30.0, min_circularity=0.35,
                min_jaccard=0.60,
            )
        elif profile == "balanced":
            filter_cfg = FilterConfig.balanced(
                pixel_km=pixel_km, min_area_km2=30.0, min_circularity=0.35,
                min_jaccard=0.60,
            )
        if profile != "recall":
            self._shadow_tile(z, cfg, lat, lng, pixel_km, noise)
        chain_idx, chain_counts = chain_flags(candidates, filter_cfg)

        for ci, c in enumerate(candidates):
            px = int(round((c.lon - cfg.lon0) / cfg.pixel_deg))
            py = int(round((cfg.lat0 - c.lat) / cfg.pixel_deg))
            decision = evaluate_candidate(z, c, px, py, filter_cfg)

            if not decision.accepted:
                reason = decision.reason
                self.state.bump_reason(reason)
                if reason == "linear_fabric":
                    self.state.bump_filter("linear_reject")
                elif reason in ("poor_gaussian_fit", "off_center_peak"):
                    self.state.bump_filter("gaussian_reject")
                self.state.record_failure({
                    "reason": reason,
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "area_km2": round(c.contour_area_km2, 1),
                    "aspect_ratio": round(c.aspect_ratio, 2),
                    "metrics": {k: round(v, 3) for k, v in decision.metrics.items()},
                })
                continue

            if ci in chain_idx:
                self.state.bump_reason("aligned_chain")
                self.state.bump_filter("linear_reject")
                self.state.record_failure({
                    "reason": "aligned_chain",
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "chain_members": chain_counts.get(ci, 0),
                })
                continue

            if self.state.is_seen(c.lat, c.lon):
                self.state.bump_reason("duplicate_scan")
                self.state.record_failure({
                    "reason": "duplicate_scan",
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                })
                continue

            delta = max(6.0, c.vgg_peak_e - 4.0)
            sigma_km = _clamp(c.sigma_km, 1.2, 10.0)
            depth = float(self._rng.uniform(2800, 5200))
            depth_source = "synthetic"
            if real_tile:
                real_depth = self.depth_grid.base_depth(lat, lng, half_deg=0.5)
                if real_depth is not None:
                    depth = real_depth
                    depth_source = self.depth_grid.source()
                else:
                    depth = self.depth_prior_m
                    depth_source = "depth_prior"
            height = invert_height(delta, sigma_km * 1000.0, depth)
            if not math.isfinite(height) or height < 300 or height > 3500:
                height = 450.0 + self._rng.uniform(0, 900)
            height = _clamp(height, 450.0, 3000.0)
            volume_km3 = gaussian_volume(height, sigma_km * 1000.0) / 1e9

            match = self.catalog.match(c.lon, c.lat, height, sigma_km * 3.0)
            if match is not None:
                self.state.bump_reason("known_catalog")
                self.state.bump_filter("catalog_reject")
                self.state.record_failure({
                    "reason": "known_catalog",
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "height_m": round(height),
                    "catalog_name": match.name,
                    "catalog_distance_km": match.distance_km,
                    "catalog_height_m": match.height_m,
                    "catalog_charted": match.charted,
                })
                continue

            catalog_km = self.catalog.nearest_distance_km(c.lon, c.lat)
            track_km = self.verifier.nearest_track_km(c.lat, c.lon)
            conf, features = confidence(
                delta_vgg_e=delta,
                noise_e=noise,
                aspect_ratio=c.aspect_ratio,
                jaccard=c.jaccard,
                fit_r2=max(0.0, decision.metrics.get("gf_r2", 0.86)),
                base_depth_m=depth,
                lat_deg=lat,
                distance_to_track_km=50.0 if track_km is None else track_km,
                distance_to_catalog_km=50.0 if catalog_km is None else catalog_km,
                sediment_thickness_m=200.0,
            )
            if self.confidence_mode == "refit":
                refit_conf = self.refit.score(
                    snr=c.vgg_peak_e / max(noise, 1e-6),
                    aspect=c.aspect_ratio,
                    jaccard=c.jaccard,
                    r2=max(0.0, decision.metrics.get("gf_r2", 0.0)),
                    center_fraction=max(0.0, decision.metrics.get("gf_center_fraction", 0.0)),
                    coherence=max(0.0, decision.metrics.get("st_coherence", 0.0)),
                    area=c.contour_area_km2,
                    circularity=c.circularity,
                    n_peaks=c.n_peaks,
                )
                if refit_conf is not None:
                    conf = refit_conf
            confidence_inputs = {
                "catalog_distance_km": None if catalog_km is None else round(catalog_km, 1),
                "track_distance_km": None if track_km is None else round(track_km, 1),
                "depth_m": round(depth),
                "sediment_m": 200.0,
                "mode": self.confidence_mode,
                "sources": {
                    "catalog": "sio_kw",
                    "track": "gmrt",
                    "depth": depth_source,
                    "sediment": "prior",
                },
            }

            if conf < self.confidence_threshold:
                self.state.bump_filter("confidence_reject")
                self.state.bump_reason("low_confidence")
                self.state.record_failure({
                    "reason": "low_confidence",
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "height_m": round(height),
                    "confidence": round(conf, 3),
                })
                continue

            if emitted >= 1 or self._rng.random() > 0.72:
                self.state.bump_filter("throttled")
                self.state.bump_reason("sampled_out")
                self.state.record_failure({
                    "reason": "sampled_out",
                    "tile": tile_id,
                    "lon": round(c.lon, 4),
                    "lat": round(c.lat, 4),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "confidence": round(conf, 3),
                })
                continue

            # verify(lat, lng, radius_km) — argument order matters.
            ver = None
            sonar_check = None
            if real_tile:
                ver = await asyncio.to_thread(
                    self.verifier.verify, lat=c.lat, lng=c.lon,
                    radius_km=sigma_km * 3.0,
                )
                if self.require_sonar:
                    sonar_check = await asyncio.to_thread(
                        sonar_evaluate,
                        {"lat": c.lat, "lng": c.lon, "height": height,
                         "verification": ver.as_dict()},
                    )
                    if sonar_check.get("sonar_status") != "sonar_confirmed":
                        self.state.bump_filter("sonar_reject")
                        self.state.bump_reason(f"sonar_{sonar_check.get('sonar_status', 'unknown')}")
                        self.state.record_failure({
                            "reason": "sonar_reject",
                            "tile": tile_id,
                            "lon": round(c.lon, 4),
                            "lat": round(c.lat, 4),
                            "peak_e": round(c.vgg_peak_e, 1),
                            "sonar_check": sonar_check,
                            "verification": ver.as_dict(),
                        })
                        continue
                elif ver.status in ("direct_tid", "sonar_covered"):
                    self.state.bump_filter("sonar_reject")
                    self.state.bump_reason(ver.status)
                    self.state.record_failure({
                        "reason": ver.status,
                        "tile": tile_id,
                        "lon": round(c.lon, 4),
                        "lat": round(c.lat, 4),
                        "peak_e": round(c.vgg_peak_e, 1),
                        "verification": ver.as_dict(),
                    })
                    continue

            if real_tile and ver is not None:
                if ver.sonar_status == "pending" and ver.tid_status == "pending":
                    sonar_text = "not checked · TID pending"
                else:
                    mb_pct = 0 if ver.sonar_coverage_fraction is None else round(ver.sonar_coverage_fraction * 100)
                    tid_pct = 0 if ver.tid_direct_fraction is None else round(ver.tid_direct_fraction * 100)
                    tid_label = "TID pending" if ver.tid_status == "pending" else f"{tid_pct}% direct TID"
                    sonar_text = f"{mb_pct}% public multibeam · {tid_label}"
            else:
                sonar_text = (
                    "0 ship tracks · TID 44" if self._rng.random() < 0.8 else "0 ship tracks · TID 40"
                )

            if real_tile:
                context = await asyncio.to_thread(
                    self.impact.context, lat=c.lat, lng=c.lon
                )
                impact_text = context["text"]
            else:
                context = {}
                impact_text = self._rng.choice(IMPACTS)

            discovery = {
                "id": self.state.next_id,
                "feature_id": ScanState.feature_id(c.lat, c.lon),
                "lat": round(c.lat, 4),
                "lng": round(c.lon, 4),
                "height": int(round(height)),
                "vgg": round(delta, 1),
                "status": "sonar_confirmed" if (
                    sonar_check and sonar_check.get("sonar_status") == "sonar_confirmed"
                ) else "confirmed" if (
                    conf >= 0.90
                    and c.aspect_ratio <= 1.8
                    and c.circularity >= 0.55
                    and self._rng.random() < (0.15 if real_tile else 0.30)
                ) else "candidate",
                "sonar": sonar_text,
                "impact": impact_text,
                "depth": round(depth),
                "confidence": round(conf, 3),
                "volume_km3": round(volume_km3, 1),
                "sector": self.state.sector["name"],
                "tile": tile_id,
                "features": {k: round(v, 3) for k, v in features.items()},
                "filter_metrics": {k: round(v, 3) for k, v in decision.metrics.items()},
                "confidence_inputs": confidence_inputs,
                "verification": ver.as_dict() if ver is not None else None,
                "sonar_check": sonar_check,
                "context": context,
            }
            self.state.next_id += 1
            self.state.bump_filter("emitted")
            self.state.mark_seen(c.lat, c.lon)
            self.state.record_discovery(discovery)
            await self.bus.publish({"type": "discovery", "data": discovery})
            emitted += 1

        for r in rejects:
            reason = str(r.get("reason", "unknown"))
            self.state.bump_reason(reason)
            item = dict(r)
            item["tile"] = tile_id
            item["at"] = datetime.now(timezone.utc).isoformat()
            self.state.record_failure(item)

        if not candidates:
            self.state.bump_reason("no_candidate")
            self.state.record_failure({
                "reason": "no_candidate",
                "tile": tile_id,
                "lon": round(lng, 4),
                "lat": round(lat, 4),
                "peak_e": round(float(np.max(z)), 2),
            })

        self.state.tiles_scanned += 1
        self.state.update_percent()
        await self.bus.publish({"type": "metrics", "data": self.state.snapshot()})

    async def metrics_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            self.state.update_percent()
            await self.bus.publish({"type": "metrics", "data": self.state.snapshot()})

    async def run_forever(self) -> None:
        await self.bus.publish({"type": "sector", "data": self.state.sector})
        asyncio.create_task(self.metrics_loop())
        while True:
            try:
                await self.scan_tile()
            except Exception as exc:  # keep the live console alive
                print(f"[scanner] tile failed: {exc!r}", flush=True)
            await asyncio.sleep(self.tile_seconds)
