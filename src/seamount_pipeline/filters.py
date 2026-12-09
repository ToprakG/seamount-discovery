"""Explicit false-positive filters for seamount candidates.

The detector already removes low-amplitude, small-area, elongated and
low-circularity components.  This module adds the three tests that catch the
false positives most often reported in the literature:

1. **linear tectonic fabric** — structure-tensor coherence.  Abyssal hills,
   fracture-zone ridges and spreading-ridge topography are linear at 10-100 km
   scales; a cone is not.
2. **non-Gaussian / multi-peak morphology** — elliptical Gaussian fit quality
   (R², centre-height fraction, axis ratio).  This follows Bi et al. (2026),
   who retain candidates only when R² >= 0.5, the centre is the dominant peak,
   and sigma_min/sigma_max >= 0.3.
3. **chain alignment** — a long line of similar candidates is more likely a
   fracture zone, ridge flank, or seamount lineament than independent cones.

Catalog dedup and sonar/TID verification live in the agent layer, not here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import gaussian_filter

from .dedup import haversine_km
from .models import Candidate


@dataclass
class FilterConfig:
    min_amplitude_e: float = 12.0
    min_area_km2: float = 30.0
    max_aspect_ratio: float = 2.5
    min_circularity: float = 0.35
    min_jaccard: float = 0.60
    min_sigma_km: float = 0.8
    max_sigma_km: float = 15.0
    pixel_km: float = 1.85
    # Gaussian morphology (Bi et al. 2026)
    min_gaussian_r2: float = 0.35
    min_center_fraction: float = 0.45
    min_axis_ratio: float = 0.30
    # Linear fabric
    max_linear_coherence: float = 0.70
    max_linear_aspect: float = 1.8
    # Chain alignment
    chain_radius_km: float = 60.0
    chain_angle_deg: float = 15.0
    chain_min_members: int = 4
    chain_min_aspect: float = 1.8

    @classmethod
    def balanced(cls, **overrides) -> "FilterConfig":
        """Compromise profile from docs/EXPERIMENTS.md (45% gate recall)."""
        base = dict(
            max_aspect_ratio=3.0,
            min_gaussian_r2=0.35,
            min_center_fraction=0.40,
            max_linear_coherence=0.80,
        )
        base.update(overrides)
        return cls(**base)

    @classmethod
    def recall_first(cls, **overrides) -> "FilterConfig":
        """Recall-first profile: 52.5% gate recall, residual FP unchanged after
        verification (see docs/EXPERIMENTS.md)."""
        base = dict(
            max_aspect_ratio=3.5,
            min_gaussian_r2=0.30,
            min_center_fraction=0.35,
            max_linear_coherence=0.85,
        )
        base.update(overrides)
        return cls(**base)


@dataclass
class FilterDecision:
    accepted: bool
    reason: str
    metrics: dict = field(default_factory=dict)


def structure_tensor_metrics(vgg: np.ndarray, cx: int, cy: int,
                             sigma: float = 2.0, radius: int = 8) -> dict:
    """Coherence and orientation of the local VGG fabric at a candidate centre.

    Returns ``coherence`` in [0, 1]: 0 for a radially symmetric cone, 1 for a
    perfectly linear ridge.  ``orientation_deg`` is the dominant gradient
    orientation modulo 180.
    """
    h, w = vgg.shape
    r = max(3, int(radius))
    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
    patch = np.asarray(vgg[y0:y1, x0:x1], dtype=float)
    if patch.shape[0] < 3 or patch.shape[1] < 3:
        return {"coherence": 0.0, "orientation_deg": 0.0, "anisotropy": 0.0, "energy": 0.0}

    gy, gx = np.gradient(patch)
    jxx = gaussian_filter(gx * gx, sigma)
    jyy = gaussian_filter(gy * gy, sigma)
    jxy = gaussian_filter(gx * gy, sigma)

    # average the tensor over the central third of the patch
    cy0 = max(0, patch.shape[0] // 3)
    cy1 = max(cy0 + 1, 2 * patch.shape[0] // 3)
    cx0 = max(0, patch.shape[1] // 3)
    cx1 = max(cx0 + 1, 2 * patch.shape[1] // 3)
    a = float(np.mean(jxx[cy0:cy1, cx0:cx1]))
    b = float(np.mean(jyy[cy0:cy1, cx0:cx1]))
    c = float(np.mean(jxy[cy0:cy1, cx0:cx1]))
    tr = a + b
    disc = math.sqrt(max(0.0, (a - b) ** 2 + 4.0 * c * c))
    l1 = 0.5 * (tr + disc)
    l2 = 0.5 * (tr - disc)
    coherence = (l1 - l2) / (l1 + l2 + 1e-12)
    orientation = 0.5 * math.degrees(math.atan2(2.0 * c, a - b)) % 180.0
    return {
        "coherence": float(coherence),
        "orientation_deg": float(orientation),
        "anisotropy": float((l1 - l2) / (l1 + l2 + 1e-12)),
        "energy": float(l1 + l2),
    }


def gaussian_fit_metrics(vgg: np.ndarray, cx: int, cy: int,
                         sigma_a_px: float, sigma_b_px: float,
                         azimuth_deg: float, patch_radius: int | None = None) -> dict:
    """Elliptical Gaussian fit quality around a candidate.

    R² is computed against the local VGG patch; ``center_fraction`` is the
    centre value divided by the patch maximum.  A ridge or multi-peak complex
    usually fails one or both tests.
    """
    sa = max(1.0, float(sigma_a_px))
    sb = max(1.0, float(sigma_b_px))
    if sa < sb:
        sa, sb = sb, sa
    r = patch_radius or max(6, int(2.5 * sa))
    h, w = vgg.shape
    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
    patch = np.asarray(vgg[y0:y1, x0:x1], dtype=float)
    if patch.size < 9:
        return {"r2": 0.0, "center_fraction": 0.0, "amplitude": 0.0}

    yy, xx = np.mgrid[y0:y1, x0:x1]
    dx = xx - cx
    dy = yy - cy
    th = math.radians(azimuth_deg)
    xp = dx * math.cos(th) + dy * math.sin(th)
    yp = -dx * math.sin(th) + dy * math.cos(th)
    base = float(np.median(patch))
    amp = max(0.0, float(np.max(patch) - base))
    model = base + amp * np.exp(-0.5 * ((xp / sa) ** 2 + (yp / sb) ** 2))
    ss_res = float(np.sum((patch - model) ** 2))
    ss_tot = float(np.sum((patch - np.mean(patch)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 0.0
    center = float(patch[cy - y0, cx - x0])
    center_fraction = center / max(float(np.max(patch)), 1e-9)
    return {
        "r2": float(max(-1.0, min(1.0, r2))),
        "center_fraction": float(center_fraction),
        "amplitude": float(amp),
    }


def chain_flags(candidates: list[Candidate],
                cfg: FilterConfig | None = None) -> tuple[set[int], dict[int, int]]:
    """Flag candidates that form a long, aligned chain.

    A seamount chain can be real, so this is a *flag* rather than an automatic
    reject; the scanner applies a confidence penalty.  A chain of at least
    ``chain_min_members`` similar-aspect candidates within ``chain_radius_km``
    and ``chain_angle_deg`` is the fracture-zone/ridge-flank signature.
    """
    cfg = cfg or FilterConfig()
    n = len(candidates)
    flags: set[int] = set()
    counts: dict[int, int] = {}
    if n < cfg.chain_min_members:
        return flags, counts

    lon = np.array([c.lon for c in candidates], dtype=float)
    lat = np.array([c.lat for c in candidates], dtype=float)
    az = np.array([c.azimuth_deg for c in candidates], dtype=float)
    asp = np.array([c.aspect_ratio for c in candidates], dtype=float)

    for i in range(n):
        dist = haversine_km(lon[i], lat[i], lon, lat)
        daz = np.abs(((az - az[i] + 90.0) % 180.0) - 90.0)
        members = np.where(
            (dist <= cfg.chain_radius_km)
            & (daz <= cfg.chain_angle_deg)
            & (asp >= cfg.chain_min_aspect)
        )[0]
        counts[i] = int(len(members))
        if len(members) >= cfg.chain_min_members:
            flags.add(i)
    return flags, counts


def evaluate_candidate(vgg: np.ndarray, candidate: Candidate, cx: int, cy: int,
                       cfg: FilterConfig | None = None) -> FilterDecision:
    """Run the explicit morphological/tectonic filters on one candidate."""
    cfg = cfg or FilterConfig()
    metrics: dict = {}

    if candidate.vgg_peak_e < cfg.min_amplitude_e:
        return FilterDecision(False, "low_amplitude", metrics)
    if candidate.contour_area_km2 < cfg.min_area_km2:
        return FilterDecision(False, "small_area", metrics)
    if candidate.aspect_ratio > cfg.max_aspect_ratio:
        return FilterDecision(False, "elongated", metrics)
    if candidate.circularity < cfg.min_circularity:
        return FilterDecision(False, "low_circularity", metrics)
    if candidate.jaccard < cfg.min_jaccard:
        return FilterDecision(False, "low_jaccard", metrics)
    if not (cfg.min_sigma_km <= candidate.sigma_km <= cfg.max_sigma_km):
        return FilterDecision(False, "bad_width", metrics)

    pixel_km = max(0.1, getattr(cfg, "pixel_km", 1.85))
    sigma_px = max(1.0, candidate.sigma_km / pixel_km)
    aspect = max(1.0, candidate.aspect_ratio)
    sigma_a_px = sigma_px * math.sqrt(aspect)
    sigma_b_px = sigma_px / math.sqrt(aspect)

    st = structure_tensor_metrics(vgg, cx, cy)
    gf = gaussian_fit_metrics(vgg, cx, cy, sigma_a_px, sigma_b_px,
                              candidate.azimuth_deg)
    metrics.update({f"st_{k}": v for k, v in st.items()})
    metrics.update({f"gf_{k}": v for k, v in gf.items()})

    if st["coherence"] > cfg.max_linear_coherence and candidate.aspect_ratio > cfg.max_linear_aspect:
        return FilterDecision(False, "linear_fabric", metrics)
    if gf["r2"] < cfg.min_gaussian_r2:
        return FilterDecision(False, "poor_gaussian_fit", metrics)
    if gf["center_fraction"] < cfg.min_center_fraction:
        return FilterDecision(False, "off_center_peak", metrics)

    return FilterDecision(True, "pass", metrics)
