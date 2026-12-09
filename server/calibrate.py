"""Calibration / ablation helper.

The ideal positive set is the 739 well-charted seamounts from SYNBATH.  That
file is not exposed on the SIO HTTP tree, and the Zenodo archive is blocked in
this environment, so this script uses **charted SIO/KW entries** as a proxy
positive set and the live `/v1/filters` counters as the negative-gate audit.

It answers three questions:

1. Of the charted seamounts, how many does the detector recover?
2. Of those, how many pass the shape/morphology gates?
3. What confidence distribution do the positives have, and is 0.50 binding?

Run while the server is up:

    PYTHONPATH=src .venv/bin/python -m server.calibrate --n 300
"""

from __future__ import annotations

import argparse
import json
import math
import random
import urllib.request
from pathlib import Path

import numpy as np

from seamount_pipeline.detect import DetectorConfig, find_candidates
from seamount_pipeline.filters import FilterConfig, evaluate_candidate
from seamount_pipeline.gravity import invert_height
from seamount_pipeline.score import confidence

from .catalog import SioCatalog
from .depth import DepthGrid
from .state import DATA_DIR, RESEARCH_DIR, ScanState

try:
    import netCDF4
except ImportError:
    netCDF4 = None


class VggReader:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "curv_SWOT_06.nc")
        self.ds = netCDF4.Dataset(self.path) if netCDF4 else None
        self.var = self.ds.variables["z"] if self.ds else None
        self.lat = self.ds.variables["lat"] if self.ds else None
        self.lon = self.ds.variables["lon"] if self.ds else None
        self.lat0 = float(self.lat[0])
        self.lon0 = float(self.lon[0])
        self.ascending = float(self.lat[-1]) > self.lat0

    def read(self, lat: float, lng: float, deg: float = 2.0):
        if self.var is None:
            return None
        n = int(round(deg * 60))
        lat_lo, lat_hi = lat - deg / 2, lat + deg / 2
        lon_lo, lon_hi = lng - deg / 2, lng + deg / 2
        h, w = self.var.shape
        if self.ascending:
            row = int(round((lat_lo - self.lat0) * 60))
        else:
            row = int(round((self.lat0 - lat_hi) * 60))
        col = int(round((lon_lo - self.lon0) * 60))
        row = max(0, min(row, h - n))
        col = max(0, min(col, w - n))
        arr = np.ma.filled(np.ma.asarray(self.var[row:row + n, col:col + n]), np.nan).astype(np.float32)
        if self.ascending:
            arr = np.flipud(arr)
        finite = np.isfinite(arr)
        if finite.mean() < 0.5:
            return None
        arr[~finite] = float(np.nanmedian(arr[finite]))
        return arr


def _api_json(path: str):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=5) as r:
            return json.loads(r.read())
    except Exception:
        return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    cat = SioCatalog()
    if cat.index is None:
        raise SystemExit("SIO catalog not staged")
    positives = np.where((cat.charted) & (cat.height >= 450) & (cat.height <= 2500))[0]
    rng = random.Random(args.seed)
    sample = rng.sample(list(positives), min(args.n, len(positives)))
    reader = VggReader()
    depth_grid = DepthGrid()

    detected = 0
    shape_pass = 0
    morph_pass = 0
    emitted = 0
    height_errors = []
    height_errors_etopo = []
    height_errors_prior = []
    confidences = []
    reject_reasons = {}

    for idx in sample:
        lat = float(cat.lat[idx])
        lng = float(cat.lon[idx])
        tile = reader.read(lat, lng, deg=2.0)
        if tile is None:
            continue
        n = tile.shape[0]
        pixel_km = 1.852 * math.cos(math.radians(lat))
        cfg = DetectorConfig(
            pixel_km=pixel_km,
            lon0=lng - 1.0 + 1 / 120,
            lat0=lat + 1.0 - 1 / 120,
            pixel_deg=1 / 60,
            min_area_km2=30.0,
        )
        cands, _ = find_candidates(tile, cfg, return_rejects=True)
        if not cands:
            reject_reasons["not_detected"] = reject_reasons.get("not_detected", 0) + 1
            continue
        detected += 1
        # nearest candidate to the catalog point
        c = min(cands, key=lambda x: (x.lon - lng) ** 2 + (x.lat - lat) ** 2)
        if abs(c.lon - lng) > 0.25 or abs(c.lat - lat) > 0.25:
            reject_reasons["offset"] = reject_reasons.get("offset", 0) + 1
            detected -= 1
            continue
        shape_pass += 1
        px = int(round((c.lon - cfg.lon0) / cfg.pixel_deg))
        py = int(round((cfg.lat0 - c.lat) / cfg.pixel_deg))
        fcfg = FilterConfig(pixel_km=pixel_km, min_area_km2=30.0)
        dec = evaluate_candidate(tile, c, px, py, fcfg)
        if not dec.accepted:
            reject_reasons[dec.reason] = reject_reasons.get(dec.reason, 0) + 1
            continue
        morph_pass += 1
        sigma_km = max(1.2, min(10.0, c.sigma_km))
        delta = max(6.0, c.vgg_peak_e - 4.0)
        depth = abs(float(cat.depth[idx])) or 4000.0
        h = invert_height(delta, sigma_km * 1000.0, depth)
        if not math.isfinite(h):
            h = 1000.0
        h = max(450.0, min(3000.0, h))
        height_errors.append(abs(h - float(cat.height[idx])))
        etopo_depth = depth_grid.base_depth(lat, lng, half_deg=0.5)
        if etopo_depth is not None:
            h2 = invert_height(delta, sigma_km * 1000.0, etopo_depth)
            if not math.isfinite(h2):
                h2 = 1000.0
            h2 = max(450.0, min(3000.0, h2))
            height_errors_etopo.append(abs(h2 - float(cat.height[idx])))
            h3 = invert_height(delta, sigma_km * 1000.0, 4000.0)
            if not math.isfinite(h3):
                h3 = 1000.0
            h3 = max(450.0, min(3000.0, h3))
            height_errors_prior.append(abs(h3 - float(cat.height[idx])))
        conf, _ = confidence(
            delta_vgg_e=delta,
            noise_e=3.7,
            aspect_ratio=c.aspect_ratio,
            jaccard=c.jaccard,
            fit_r2=max(0.0, dec.metrics.get("gf_r2", 0.5)),
            base_depth_m=depth,
            lat_deg=lat,
            distance_to_track_km=30.0,
            distance_to_catalog_km=30.0,
            sediment_thickness_m=200.0,
        )
        confidences.append(conf)
        if conf >= 0.50:
            emitted += 1

    filters_api = _api_json("/v1/filters")
    gate_counts = (filters_api.get("filters") or {}).get("by_reason", {})
    n = len(sample)
    conf_sorted = sorted(confidences)
    p05 = conf_sorted[int(0.05 * (len(conf_sorted) - 1))] if conf_sorted else None
    p50 = conf_sorted[len(conf_sorted) // 2] if conf_sorted else None

    result = {
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(),
        "positive_source": "SIO/KW charted entries (proxy; 739 well-charted file unavailable)",
        "sampled": n,
        "detected": detected,
        "detection_rate": round(detected / n, 4) if n else 0,
        "shape_pass": shape_pass,
        "shape_rate": round(shape_pass / n, 4) if n else 0,
        "morphology_pass": morph_pass,
        "morphology_rate": round(morph_pass / n, 4) if n else 0,
        "confidence_pass_050": emitted,
        "height_mae_m": round(float(np.mean(height_errors)), 1) if height_errors else None,
        "height_p90_m": round(float(np.percentile(height_errors, 90)), 1) if height_errors else None,
        "height_mae_etopo_m": round(float(np.mean(height_errors_etopo)), 1) if height_errors_etopo else None,
        "height_p90_etopo_m": round(float(np.percentile(height_errors_etopo, 90)), 1) if height_errors_etopo else None,
        "height_mae_prior_m": round(float(np.mean(height_errors_prior)), 1) if height_errors_prior else None,
        "height_p90_prior_m": round(float(np.percentile(height_errors_prior, 90)), 1) if height_errors_prior else None,
        "etopo_depth_available": len(height_errors_etopo),
        "confidence_p05": round(p05, 3) if p05 is not None else None,
        "confidence_p50": round(p50, 3) if p50 is not None else None,
        "reject_reasons": reject_reasons,
        "live_gate_counts": gate_counts,
        "note": "Confidence uses placeholder track distance; treat as a ranking signal, not a verified probability.",
    }
    out = RESEARCH_DIR / "calibration.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
