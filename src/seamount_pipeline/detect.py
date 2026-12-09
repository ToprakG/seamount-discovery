"""Simplified tile detector for the reference pipeline.

This is deliberately small: it demonstrates the contract (smoothed VGG ->
thresholded components -> peak/ellipse/shape metrics -> Candidate) without
pulling in a full contouring/watershed stack.  Production should use
``skimage.measure.find_contours`` or GDAL contours plus marker-controlled
watershed for multi-peak complexes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter, label, maximum_filter

from .models import Candidate


@dataclass
class DetectorConfig:
    smoothing_sigma_cells: float = 1.4
    local_max_window: int = 7
    threshold_e: float = 12.0
    min_area_km2: float = 30.0
    pixel_km: float = 1.85
    max_aspect_ratio: float = 2.5
    min_circularity: float = 0.35
    # tile geotransform: cell-centre lon/lat of the upper-left pixel
    lon0: float = 0.0
    lat0: float = 0.0
    pixel_deg: float = 1.0 / 60.0


def local_noise(vgg: np.ndarray) -> float:
    """Robust background noise estimate (1.4826 * MAD), in Eotvos."""
    med = np.median(vgg)
    mad = np.median(np.abs(vgg - med))
    return float(1.4826 * mad)


def find_candidates(vgg: np.ndarray, cfg: DetectorConfig | None = None,
                    return_rejects: bool = False):
    """Detect candidate seamounts in a 2-D VGG tile.

    Parameters
    ----------
    vgg : 2-D array of VGG in Eotvos
    cfg : DetectorConfig
    return_rejects : if True, return ``(candidates, rejects)``; otherwise only
        the candidate list.  Rejects carry a ``reason`` for daily failure-case
        mining.

    Returns
    -------
    list[Candidate] or (list[Candidate], list[dict])
    """
    cfg = cfg or DetectorConfig()
    if vgg.ndim != 2:
        raise ValueError("vgg must be 2-D")

    smooth = gaussian_filter(vgg.astype(np.float64), cfg.smoothing_sigma_cells)
    mask = smooth >= cfg.threshold_e
    labels, n = label(mask)
    rejects: list[dict] = []
    if n == 0:
        return ([], rejects) if return_rejects else []

    # local maxima are used as a sanity check / centre refinement
    maxima = (smooth == maximum_filter(smooth, size=cfg.local_max_window)) & mask

    min_pixels = cfg.min_area_km2 / (cfg.pixel_km ** 2)
    candidates: list[Candidate] = []

    for lab in range(1, n + 1):
        ys, xs = np.where(labels == lab)
        if len(xs) == 0:
            continue
        vals = smooth[ys, xs]
        peak = float(vals.max())
        cx0 = float(xs.mean())
        cy0 = float(ys.mean())
        lon0 = cfg.lon0 + cx0 * cfg.pixel_deg
        lat0 = cfg.lat0 - cy0 * cfg.pixel_deg
        area_km2 = len(xs) * cfg.pixel_km ** 2

        if len(xs) < min_pixels:
            rejects.append({
                "reason": "small_area",
                "peak_e": peak,
                "area_km2": area_km2,
                "lon": lon0,
                "lat": lat0,
            })
            continue

        weights = np.clip(vals - cfg.threshold_e, 0.0, None)
        if weights.sum() <= 0:
            rejects.append({
                "reason": "flat_component",
                "peak_e": peak,
                "area_km2": area_km2,
                "lon": lon0,
                "lat": lat0,
            })
            continue

        cx = float(np.average(xs, weights=weights))
        cy = float(np.average(ys, weights=weights))
        lon = cfg.lon0 + cx * cfg.pixel_deg
        lat = cfg.lat0 - cy * cfg.pixel_deg

        # weighted covariance -> ellipse axes
        dx = xs - cx
        dy = ys - cy
        cov = np.array(
            [
                [np.average(dx * dx, weights=weights), np.average(dx * dy, weights=weights)],
                [np.average(dx * dy, weights=weights), np.average(dy * dy, weights=weights)],
            ]
        )
        evals, evecs = np.linalg.eigh(cov)
        order = np.argsort(evals)[::-1]
        evals = np.clip(evals[order], 0.0, None)
        evecs = evecs[:, order]
        sigma_a = math.sqrt(max(evals[0], 0.0)) * cfg.pixel_km
        sigma_b = math.sqrt(max(evals[1], 0.0)) * cfg.pixel_km
        if sigma_b <= 0:
            rejects.append({
                "reason": "degenerate_ellipse",
                "peak_e": peak,
                "area_km2": area_km2,
                "lon": lon,
                "lat": lat,
            })
            continue
        aspect = sigma_a / sigma_b

        area_km2 = len(xs) * cfg.pixel_km ** 2
        perimeter_pixels = _perimeter(labels, lab)
        perimeter_km = perimeter_pixels * cfg.pixel_km
        circularity = 0.0
        if perimeter_km > 0:
            circularity = 4.0 * math.pi * area_km2 / (perimeter_km ** 2)
        circularity = min(1.0, circularity)

        if aspect > cfg.max_aspect_ratio:
            rejects.append({
                "reason": "elongated",
                "peak_e": peak,
                "area_km2": area_km2,
                "aspect_ratio": aspect,
                "circularity": circularity,
                "lon": lon,
                "lat": lat,
            })
            continue
        if circularity < cfg.min_circularity:
            rejects.append({
                "reason": "low_circularity",
                "peak_e": peak,
                "area_km2": area_km2,
                "aspect_ratio": aspect,
                "circularity": circularity,
                "lon": lon,
                "lat": lat,
            })
            continue

        # crude Jaccard proxy: component area vs fitted ellipse area
        ellipse_area = math.pi * sigma_a * sigma_b
        jaccard = min(1.0, area_km2 / ellipse_area) if ellipse_area > 0 else 0.0
        azimuth = math.degrees(math.atan2(evecs[1, 0], evecs[0, 0])) % 180.0

        candidates.append(
            Candidate(
                lon=lon,
                lat=lat,
                vgg_peak_e=peak,
                contour_area_km2=area_km2,
                sigma_km=0.5 * (sigma_a + sigma_b),
                aspect_ratio=aspect,
                azimuth_deg=azimuth,
                jaccard=jaccard,
                circularity=circularity,
                n_peaks=int(maxima[ys, xs].sum()),
            )
        )

    return (candidates, rejects) if return_rejects else candidates


def _perimeter(labels: np.ndarray, lab: int) -> int:
    """Count boundary pixels of a labelled component (4-neighbourhood)."""
    comp = labels == lab
    padded = np.pad(comp, 1, mode="constant", constant_values=False)
    interior = (
        padded[1:-1, 1:-1]
        & padded[:-2, 1:-1]
        & padded[2:, 1:-1]
        & padded[1:-1, :-2]
        & padded[1:-1, 2:]
    )
    boundary = comp & ~interior
    return int(boundary.sum())
