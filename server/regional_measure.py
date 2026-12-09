"""Measure the downloaded EMODnet grids at the four candidate sites.

The downloaded EMODnet products are high-resolution survey areas, not
pre-measured seamounts.  This module samples a 15 km disc around each candidate
and applies the same relief / offset / valid-fraction test used elsewhere.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from pathlib import Path

import netCDF4
import numpy as np

from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
REGIONAL = DATA_DIR / "regional"
OUT = CAND / "regional_measurements.csv"
RADIUS_KM = 15.0


def _hav_km(lat: float, lng: float, lat2: np.ndarray, lng2: np.ndarray) -> np.ndarray:
    p1 = math.radians(lat)
    p2 = np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lng2 - lng)
    h = np.sin(dp / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def _grid_for(dataset_id: str) -> Path | None:
    for path in sorted((REGIONAL / "emodnet").glob("*/*.nc")):
        name = path.name.lower().replace("_", " ")
        target = dataset_id.lower().replace("_", " ")
        if target in name:
            return path
    return None


def measure(candidate: dict, path: Path) -> dict:
    ds = netCDF4.Dataset(path)
    lon = np.asarray(ds.variables["lon"][:])
    lat = np.asarray(ds.variables["lat"][:])
    z = np.ma.filled(ds.variables["elevation"][:], np.nan)
    ds.close()

    y0 = int(np.argmin(np.abs(lat - candidate["lat"])))
    x0 = int(np.argmin(np.abs(lon - candidate["lng"])))
    # 0.25 degrees is ~28 km; enough for a 15 km disc.
    iy = np.where((lat >= candidate["lat"] - 0.25) & (lat <= candidate["lat"] + 0.25))[0]
    ix = np.where((lon >= candidate["lng"] - 0.25) & (lon <= candidate["lng"] + 0.25))[0]
    out = {
        "feature_id": candidate["feature_id"],
        "dataset": candidate.get("emodnet_id") or path.stem,
        "resolution_m": candidate.get("emodnet_resolution") or "",
        "grid": str(path.relative_to(DATA_DIR)),
        "height_m": candidate["height"],
        "base_m": None,
        "summit_m": None,
        "relief_m": None,
        "relief_ratio": None,
        "peak_offset_km": None,
        "valid_fraction": None,
        "cells_15km": 0,
        "status": "no_data",
        "reason": "",
    }
    if len(iy) < 4 or len(ix) < 4:
        out["reason"] = "candidate outside grid extent"
        return out

    zz = z[np.ix_(iy, ix)]
    yy, xx = np.meshgrid(lat[iy], lon[ix], indexing="ij")
    dist = _hav_km(candidate["lat"], candidate["lng"], yy, xx)
    valid = np.isfinite(zz) & (zz < 0)
    near = valid & (dist <= RADIUS_KM)
    total = dist <= RADIUS_KM
    out["cells_15km"] = int(total.sum())
    out["valid_fraction"] = round(float(near.sum()) / max(1, int(total.sum())), 3)
    if near.sum() < 10:
        out["reason"] = "no valid negative soundings within 15 km"
        return out

    ring = valid & (dist >= 0.6 * RADIUS_KM) & (dist <= 0.95 * RADIUS_KM)
    base = float(np.median(zz[ring if ring.sum() > 10 else near]))
    depth = np.where(valid, -zz, np.inf)
    peak_idx = np.unravel_index(np.argmin(depth), depth.shape)
    summit = float(depth[peak_idx])
    relief = (-base) - summit
    offset = float(dist[peak_idx])
    ratio = relief / float(candidate["height"]) if candidate["height"] else 0.0
    out.update({
        "base_m": round(base, 1),
        "summit_m": round(-summit, 1),
        "relief_m": round(relief, 1),
        "relief_ratio": round(ratio, 2),
        "peak_offset_km": round(offset, 1),
    })
    ok = (
        relief >= 300.0
        and 0.4 <= ratio <= 4.0
        and offset / 111.0 <= 0.08
        and out["valid_fraction"] >= 0.2
    )
    out["status"] = "sonar_confirmed" if ok else "rejected_shape"
    if not ok:
        reasons = []
        if relief < 300:
            reasons.append("relief < 300 m")
        if not (0.4 <= ratio <= 4.0):
            reasons.append("relief/height outside 0.4–4")
        if offset / 111.0 > 0.08:
            reasons.append("peak offset > 0.08°")
        if out["valid_fraction"] < 0.2:
            reasons.append("valid fraction < 0.2")
        out["reason"] = "; ".join(reasons)
    return out


def main() -> None:
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    rows = []
    for r in csv.DictReader((CAND / "regional_coverage.csv").open(encoding="utf-8")):
        if (r.get("emodnet_n") or "0") == "0":
            continue
        row = con.execute(
            "SELECT feature_id, lat, lng, height FROM candidates WHERE feature_id=?",
            (r["feature_id"],),
        ).fetchone()
        if not row:
            continue
        cand = dict(row)
        cand["emodnet_id"] = r.get("emodnet_id")
        cand["emodnet_resolution"] = r.get("emodnet_resolution")
        path = _grid_for(r.get("emodnet_id") or "")
        if path is None:
            rows.append({"feature_id": row["feature_id"], "dataset": r.get("emodnet_id"),
                         "status": "no_data", "reason": "downloaded grid not found"})
            continue
        rows.append(measure(cand, path))
    con.close()

    fields = list(rows[0].keys()) if rows else ["feature_id", "status"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    summary = {
        "candidates": len(rows),
        "confirmed": sum(1 for r in rows if r.get("status") == "sonar_confirmed"),
        "rejected": sum(1 for r in rows if r.get("status") == "rejected_shape"),
        "no_data": sum(1 for r in rows if r.get("status") == "no_data"),
        "rows": rows,
    }
    (CAND / "regional_measurements_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("candidates", "confirmed", "rejected", "no_data")}, indent=2))
    for r in rows:
        print(r["feature_id"], r.get("dataset"), r["status"], r.get("relief_m"),
              r.get("peak_offset_km"), r.get("valid_fraction"), r.get("reason"))


if __name__ == "__main__":
    main()
