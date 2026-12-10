"""Robust radial fit for a sonar patch.

The legacy measurement uses `base = median(ring)` and `relief = base - min(z)`.
That is sensitive to a regional slope, a second edifice, or a single outlier.
This module fits:

    depth(x, y) = b0 + bx*x + by*y - A * exp(-r^2 / (2*sigma^2))

with a robust loss, and returns relief (A), radius (sigma), peak offset, base,
and fit quality. Coordinates are local kilometres.

Run directly to test one candidate:
  PYTHONPATH=src .venv/bin/python -m server.sonar_fit --lat -14.9361 --lng -137.536
"""

from __future__ import annotations

import argparse
import math

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares

from .sonar_confirm import ncei_patch


def _grid(shape: tuple[int, int], half: float, lat: float):
    rows, cols = shape
    y = (np.arange(rows) - (rows - 1) / 2) / max(1, rows - 1) * 2 * half * 111.0
    x = (np.arange(cols) - (cols - 1) / 2) / max(1, cols - 1) * 2 * half * 111.0 * math.cos(
        math.radians(lat)
    )
    return np.meshgrid(x, y)


def fit_patch_mf(arr: np.ndarray, lat: float, half: float = 0.15,
                 sigma_km: float = 3.0) -> dict | None:
    """Plane-detrended matched filter with a fixed Gaussian scale.

    More stable than the nonlinear fit: the plane removes regional slope, and a
    normalized Gaussian convolution gives relief and center without a
    free sigma that can collapse onto noise.
    """
    valid = np.isfinite(arr) & (arr < 0)
    if valid.sum() < 50 or valid.mean() < 0.05:
        return None
    depth = np.where(valid, -arr, np.nan)
    X, Y = _grid(arr.shape, half, lat)
    r = np.hypot(X, Y)
    ring = valid & (r >= 0.6 * half * 111) & (r <= 0.95 * half * 111)
    if ring.sum() < 30:
        ring = valid
    A = np.column_stack([np.ones(ring.sum()), X[ring], Y[ring]])
    coef, *_ = np.linalg.lstsq(A, depth[ring], rcond=None)
    plane = coef[0] + coef[1] * X + coef[2] * Y
    resid = np.where(valid, depth - plane, 0.0)
    km_per_px = 2 * half * 111.0 / max(1, arr.shape[0] - 1)
    sig_px = max(1.0, sigma_km / km_per_px)
    num = gaussian_filter(resid, sig_px, mode="nearest")
    den = gaussian_filter(valid.astype(float), sig_px, mode="nearest")
    resp = np.where(den > 0.05, num / np.maximum(den, 1e-6), 0.0)
    iy, ix = np.unravel_index(np.argmax(resp), resp.shape)
    relief = float(resp[iy, ix])
    offset = float(np.hypot(X[iy, ix], Y[iy, ix]))
    model = np.where(valid, plane + relief * np.exp(-((X - X[iy, ix]) ** 2 +
                                                     (Y - Y[iy, ix]) ** 2) /
                                                   (2 * sigma_km ** 2)), np.nan)
    rms = float(np.sqrt(np.nanmean((depth - model) ** 2)))
    return {
        "ok": True,
        "base_m": round(float(coef[0]), 1),
        "relief_fit_m": round(relief, 1),
        "sigma_km": round(sigma_km, 2),
        "radius_km": round(2 * sigma_km, 2),
        "offset_km": round(offset, 2),
        "slope_x_m_per_km": round(float(coef[1]), 2),
        "slope_y_m_per_km": round(float(coef[2]), 2),
        "rms_m": round(rms, 1),
        "n_valid": int(valid.sum()),
        "valid_fraction": round(float(valid.mean()), 3),
        "fit_ok": bool(relief >= 100.0),
    }


def fit_patch(arr: np.ndarray, lat: float, half: float = 0.15) -> dict | None:
    valid = np.isfinite(arr) & (arr < 0)
    if valid.sum() < 50 or valid.mean() < 0.05:
        return None
    depth = np.where(valid, -arr, np.nan)
    X, Y = _grid(arr.shape, half, lat)

    # subsample for speed, keep every other cell
    mask = valid.copy()
    mask[::2, ::2] = False
    use = mask & np.isfinite(depth)
    if use.sum() < 50:
        use = valid & np.isfinite(depth)
    x = X[use]
    y = Y[use]
    d = depth[use]

    # initial guess
    ring = valid & (np.hypot(X, Y) >= 0.6 * half * 111) & (np.hypot(X, Y) <= 0.95 * half * 111)
    b0 = float(np.nanmedian(depth[ring])) if ring.sum() > 20 else float(np.nanmedian(d))
    i = np.nanargmin(depth)
    iy, ix = np.unravel_index(i, depth.shape)
    x0 = float(X[iy, ix])
    y0 = float(Y[iy, ix])
    amp = max(50.0, b0 - float(np.nanmin(depth)))
    sigma = 3.0

    def resid(p):
        b, bx, by, a, s, cx, cy = p
        r2 = (x - cx) ** 2 + (y - cy) ** 2
        model = b + bx * x + by * y - a * np.exp(-r2 / (2 * s * s))
        return model - d

    p0 = [b0, 0.0, 0.0, amp, sigma, x0, y0]
    bounds = (
        [0.0, -300.0, -300.0, 0.0, 0.5, -20.0, -20.0],
        [11000.0, 300.0, 300.0, 6000.0, 20.0, 20.0, 20.0],
    )
    try:
        res = least_squares(resid, p0, bounds=bounds, loss="soft_l1", f_scale=20.0,
                            max_nfev=200, xtol=1e-4, ftol=1e-4)
    except Exception:
        return None
    b, bx, by, a, s, cx, cy = [float(v) for v in res.x]
    rms = float(np.sqrt(np.mean(res.fun ** 2)))
    offset = math.hypot(cx, cy)
    return {
        "ok": True,
        "base_m": round(b, 1),
        "relief_fit_m": round(a, 1),
        "sigma_km": round(s, 2),
        "radius_km": round(2.0 * s, 2),
        "offset_km": round(offset, 2),
        "slope_x_m_per_km": round(bx, 2),
        "slope_y_m_per_km": round(by, 2),
        "rms_m": round(rms, 1),
        "n_valid": int(valid.sum()),
        "valid_fraction": round(float(valid.mean()), 3),
        "fit_ok": bool(rms < 150.0 and a >= 100.0),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lng", type=float, required=True)
    ap.add_argument("--half", type=float, default=0.15)
    args = ap.parse_args()
    arr = ncei_patch(args.lat, args.lng, half=args.half)
    fit = fit_patch(arr, args.lat, args.half)
    print(fit)


if __name__ == "__main__":
    main()
