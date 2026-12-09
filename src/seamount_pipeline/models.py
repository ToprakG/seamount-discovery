"""Dataclasses shared by the reference pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Candidate:
    lon: float
    lat: float
    vgg_peak_e: float
    contour_area_km2: float
    sigma_km: float
    aspect_ratio: float
    azimuth_deg: float
    jaccard: float
    circularity: float
    n_peaks: int = 1
    tile_id: str = ""


@dataclass
class Inversion:
    height_m: float
    height_sigma_m: float
    sigma_km: float
    base_depth_m: float
    summit_depth_m: float
    volume_km3: float
    cone_volume_km3: float
    rms_e: float
    r2: float
    model: str = "gaussian_3d_fft"


@dataclass
class Novelty:
    nearest_catalog: Optional[str] = None
    catalog_distance_km: Optional[float] = None
    tid_class: str = "unknown"
    direct_fraction: float = 0.0
    sonar_coverage_fraction: float = 0.0
    gazetteer_distance_km: Optional[float] = None


@dataclass
class Discovery:
    id: str
    status: str
    candidate: Candidate
    inversion: Inversion
    novelty: Novelty
    confidence: float
    features: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
