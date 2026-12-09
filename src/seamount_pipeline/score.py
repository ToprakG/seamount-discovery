"""Confidence scoring for seamount candidates."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ScoreWeights:
    beta0: float = -4.0
    snr: float = 1.2
    shape: float = 1.5
    fit: float = 1.0
    depth: float = 0.8
    latitude: float = 1.5
    sonar: float = 0.6
    novelty: float = 1.8
    sediment: float = 0.7


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def snr_score(delta_vgg_e: float, noise_e: float) -> float:
    if noise_e <= 0:
        return 0.0
    snr = max(0.0, delta_vgg_e) / noise_e
    return 1.0 - math.exp(-0.5 * (snr / 3.0) ** 2)


def shape_score(aspect_ratio: float, jaccard: float) -> float:
    a = max(1.0, aspect_ratio)
    shape = math.exp(-0.5 * ((a - 1.0) / 0.6) ** 2)
    overlap = min(1.0, max(0.0, (jaccard - 0.5) / 0.5))
    return shape * overlap


def depth_score(base_depth_m: float) -> float:
    # Favour 1,500-5,500 m; taper smoothly outside.
    shallow = 1.0 / (1.0 + math.exp(-(base_depth_m - 1500.0) / 500.0))
    deep = 1.0 / (1.0 + math.exp((base_depth_m - 5500.0) / 500.0))
    return shallow * deep


def latitude_score(lat_deg: float) -> float:
    return 1.0 / (1.0 + math.exp((abs(lat_deg) - 62.0) / 4.0))


def sonar_score(distance_to_track_km: float) -> float:
    return min(1.0, max(0.0, distance_to_track_km / 25.0))


def novelty_score(distance_to_catalog_km: float) -> float:
    return 1.0 - math.exp(-(distance_to_catalog_km ** 2) / (2.0 * 8.0 ** 2))


def sediment_score(thickness_m: float) -> float:
    return 1.0 / (1.0 + math.exp((thickness_m - 1000.0) / 500.0))


def confidence(
    *,
    delta_vgg_e: float,
    noise_e: float,
    aspect_ratio: float,
    jaccard: float,
    fit_r2: float,
    base_depth_m: float,
    lat_deg: float,
    distance_to_track_km: float,
    distance_to_catalog_km: float,
    sediment_thickness_m: float,
    weights: ScoreWeights | None = None,
) -> tuple[float, dict]:
    """Return (confidence 0-1, evidence dict)."""
    w = weights or ScoreWeights()
    features = {
        "snr": snr_score(delta_vgg_e, noise_e),
        "shape": shape_score(aspect_ratio, jaccard),
        "fit": min(1.0, max(0.0, fit_r2)),
        "depth": depth_score(base_depth_m),
        "latitude": latitude_score(lat_deg),
        "sonar": sonar_score(distance_to_track_km),
        "novelty": novelty_score(distance_to_catalog_km),
        "sediment": sediment_score(sediment_thickness_m),
    }
    z = (
        w.beta0
        + w.snr * features["snr"]
        + w.shape * features["shape"]
        + w.fit * features["fit"]
        + w.depth * features["depth"]
        + w.latitude * features["latitude"]
        + w.sonar * features["sonar"]
        + w.novelty * features["novelty"]
        + w.sediment * features["sediment"]
    )
    return _sigmoid(z), features
