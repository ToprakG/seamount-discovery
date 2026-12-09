"""Gravity model for Gaussian seamounts.

The closed-form peak is exact for a thin sheet of constant surface density on a
flat seafloor.  The radial profile is the Hankel transform of the same model.
The production pipeline should use a full 3-D Parker/FFT forward model and the
same 16 km low-pass filter used to build the SIO VGG grid; this module provides
the fast analytic core, a profile-fit reference, and unit-testable equations.

References
----------
Gevorgian et al. (2023), Earth and Space Science 10, e2022EA002331.
Sandwell et al. (2022), Earth and Space Science 9, e2021EA002069.
Yu et al. (2024), Science 386, 1251-1256.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import erfcx, j0

G = 6.67430e-11  # m^3 kg^-1 s^-2
EOTVOS = 1.0e9  # multiply s^-2 by this to get Eotvos


def phi(sigma: float, depth: float) -> float:
    """Geometrical kernel Phi(sigma, d), in m^-1.

    Phi = I0 * (1 + d^2/sigma^2) - d/sigma^2
    I0  = sqrt(pi/2)/sigma * exp(d^2/(2 sigma^2)) * erfc(d/(sqrt(2) sigma))

    ``erfcx`` is used to avoid overflow for small sigma.
    """
    if sigma <= 0 or depth <= 0:
        raise ValueError("sigma and depth must be positive")
    x = depth / (math.sqrt(2.0) * sigma)
    i0 = math.sqrt(math.pi / 2.0) / sigma * erfcx(x)
    return i0 * (1.0 + depth * depth / (sigma * sigma)) - depth / (sigma * sigma)


def vgg_peak(
    height: float,
    sigma: float,
    depth: float,
    drho: float = 1770.0,
) -> float:
    """Unfiltered VGG peak directly above a Gaussian edifice, in Eotvos.

    Parameters
    ----------
    height : edifice height, m
    sigma : Gaussian width, m
    depth : base depth below sea surface, m
    drho : density contrast, kg m^-3 (default 2800 - 1030)
    """
    return 2.0 * math.pi * G * drho * height * phi(sigma, depth) * EOTVOS


def vgg_profile(
    r: np.ndarray | float,
    height: float,
    sigma: float,
    depth: float,
    drho: float = 1770.0,
    nk: int = 4000,
) -> np.ndarray:
    """Radial VGG profile of a Gaussian thin sheet, in Eotvos.

    Gamma(r) = 2 pi G drho H sigma^2
               * integral_0^inf k^2 exp(-k d - k^2 sigma^2/2) J0(k r) dk

    The integral is evaluated on a fixed logarithmic/linear k grid.  This is a
    reference implementation; use an FFT for production speed.
    """
    r_arr = np.atleast_1d(np.asarray(r, dtype=float))
    # k scale: the integrand is negligible beyond ~10/depth and ~10/sigma.
    k_max = max(10.0 / depth, 10.0 / sigma, 1.0 / max(r_arr.max(), 1.0))
    k = np.linspace(0.0, k_max, nk)
    base = 2.0 * math.pi * G * drho * height * sigma * sigma
    kernel = k * k * np.exp(-k * depth - 0.5 * (k * sigma) ** 2)
    out = np.empty_like(r_arr, dtype=float)
    for i, ri in enumerate(r_arr):
        out[i] = base * np.trapezoid(kernel * j0(k * ri), k) * EOTVOS
    return out


def invert_height(
    vgg_obs: float,
    sigma: float,
    depth: float,
    drho: float = 1770.0,
) -> float:
    """Invert an observed (unfiltered) VGG peak for height, in metres.

    This is the direct analytic inverse.  In production, fit the full profile
    because peak amplitude alone is ill-conditioned for broad or low features.
    """
    denom = 2.0 * math.pi * G * drho * phi(sigma, depth) * EOTVOS
    if denom <= 0:
        raise ValueError("non-positive kernel; check sigma/depth")
    return float(vgg_obs / denom)


def gaussian_volume(height: float, sigma: float) -> float:
    """Volume of a Gaussian edifice, m^3: V = 2 pi H sigma^2."""
    return 2.0 * math.pi * height * sigma * sigma


def cone_volume(height: float, sigma: float) -> float:
    """Volume of the equivalent cone with base radius R_b = 3 sigma, m^3."""
    radius = 3.0 * sigma
    return math.pi * radius * radius * height / 3.0


def mass(height: float, sigma: float, drho: float = 1770.0) -> float:
    """Edifice mass in kg."""
    return drho * gaussian_volume(height, sigma)


@dataclass
class ProfileFit:
    height: float
    sigma: float
    rms: float
    r2: float
    success: bool
    message: str


def fit_profile(
    r: np.ndarray,
    gamma_obs: np.ndarray,
    depth: float,
    drho: float = 1770.0,
    sigma_over_height: float = 2.4,
    height_bounds: tuple[float, float] = (100.0, 3000.0),
    sigma_bounds: tuple[float, float] = (800.0, 15000.0),
    prior_weight: float = 0.2,
    nk: int = 2000,
) -> ProfileFit:
    """Fit H and sigma to a radial VGG profile with a soft sigma/H prior.

    The fit is a bounded Nelder-Mead search started from the best point on a
    coarse grid.  Units: r and sigma in metres, gamma in Eotvos, depth in
    metres, drho in kg m^-3.
    """
    r = np.asarray(r, dtype=float)
    gamma_obs = np.asarray(gamma_obs, dtype=float)
    if r.shape != gamma_obs.shape or r.size < 4:
        raise ValueError("r and gamma_obs must be equal-length arrays")

    h_lo, h_hi = height_bounds
    s_lo, s_hi = sigma_bounds

    def objective(log_params: np.ndarray) -> float:
        h = math.exp(log_params[0])
        s = math.exp(log_params[1])
        model = vgg_profile(r, h, s, depth, drho, nk=nk)
        resid = model - gamma_obs
        data_term = float(np.mean(resid * resid))
        prior = ((s - sigma_over_height * h) / (0.3 * sigma_over_height * h)) ** 2
        return data_term + prior_weight * prior

    # coarse grid, geometric in H and sigma
    h_grid = np.geomspace(h_lo, h_hi, 18)
    s_grid = np.geomspace(s_lo, s_hi, 14)
    best = (math.inf, h_grid[0], s_grid[0])
    for h in h_grid:
        for s in s_grid:
            val = objective(np.array([math.log(h), math.log(s)]))
            if val < best[0]:
                best = (val, h, s)

    res = minimize(
        objective,
        x0=np.array([math.log(best[1]), math.log(best[2])]),
        method="Nelder-Mead",
        options={"maxiter": 400, "xatol": 1e-4, "fatol": 1e-6},
    )
    h = float(math.exp(res.x[0]))
    s = float(math.exp(res.x[1]))
    model = vgg_profile(r, h, s, depth, drho, nk=nk)
    resid = gamma_obs - model
    ss_res = float(np.sum(resid * resid))
    ss_tot = float(np.sum((gamma_obs - gamma_obs.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return ProfileFit(
        height=h,
        sigma=s,
        rms=float(np.sqrt(np.mean(resid * resid))),
        r2=r2,
        success=bool(res.success),
        message=str(res.message),
    )


def sediment_corrected_height(
    height_inv: float,
    sediment_thickness: float,
    rho_rock: float = 2800.0,
    rho_water: float = 1030.0,
    rho_sediment: float = 1900.0,
    alpha: float = 0.5,
) -> float:
    """First-order sediment correction for a VGG-derived height.

    Two effects are combined:
    1. the edifice volume is partly sediment, reducing the effective density
       contrast;
    2. the summit is buried, so the true relief is larger than the gravity
       relief by a fraction of the sediment thickness.

    Parameters are in metres / kg m^-3.  Returns corrected height in metres.
    """
    if height_inv <= 0:
        raise ValueError("height_inv must be positive")
    drho_bw = rho_rock - rho_water
    frac = min(1.0, max(0.0, sediment_thickness / height_inv))
    drho_eff = drho_bw - frac * (rho_sediment - rho_water)
    if drho_eff <= 0:
        return height_inv
    return height_inv * (drho_bw / drho_eff) + alpha * max(0.0, sediment_thickness)


def height_uncertainty(height: float, vgg_sigma_rel: float = 0.15,
                       drho_rel: float = 0.10) -> float:
    """Practical 1-sigma height uncertainty in metres.

    Uses max(270 m, 20% H) as the reporting floor, inflated by the relative
    errors in the VGG peak and density contrast.
    """
    propagated = height * math.sqrt(vgg_sigma_rel ** 2 + drho_rel ** 2)
    return max(270.0, 0.20 * height, propagated)
