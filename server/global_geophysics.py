"""Apply VGG_34, GlobSed, plate-boundary and EMAG2v3 masks to all 9,442
non-sonar candidates.

This is a geophysical screening pass, not a confirmation.  A candidate is
"multi-physics clean" only if all four independent tests pass:

  * VGG_34 anomaly >= 12 E within 0.15 deg of the candidate
  * GlobSed thickness < 500 m
  * nearest plate boundary > 50 km
  * EMAG2v3 local peak-to-peak anomaly >= 15 nT within 15 km
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from pathlib import Path

import netCDF4
import numpy as np
import rasterio
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from .state import DATA_DIR

OUT = DATA_DIR / "candidates" / "global_geophysics.csv"
SUMMARY = DATA_DIR / "candidates" / "global_geophysics_summary.json"
RADIUS_DEG = 0.15


def _vgg(ds, lat: float, lng: float) -> dict:
    latv = ds.variables["lat"]
    lonv = ds.variables["lon"]
    z = ds.variables["z"]
    lat0, lon0 = float(latv[0]), float(lonv[0])
    dlat = float(latv[1] - latv[0])
    dlon = float(lonv[1] - lonv[0])
    iy = int(round((lat - lat0) / dlat))
    ix = int(round((lng - lon0) / dlon))
    n = int(round(RADIUS_DEG / abs(dlat)))
    y0, y1 = max(0, iy - n), min(z.shape[0], iy + n + 1)
    x0, x1 = max(0, ix - n), min(z.shape[1], ix + n + 1)
    patch = np.asarray(z[y0:y1, x0:x1], dtype=float)
    if patch.size == 0:
        return {"peak": 0.0, "center": 0.0, "offset": 9.0, "snr": 0.0}
    peak = float(np.nanmax(patch))
    pi = np.unravel_index(np.nanargmax(patch), patch.shape)
    center = float(patch[min(patch.shape[0] - 1, max(0, iy - y0)),
                         min(patch.shape[1] - 1, max(0, ix - x0))])
    base = float(np.nanmedian(patch))
    noise = 1.4826 * float(np.nanmedian(np.abs(patch - base)))
    off = math.hypot((pi[0] + y0 - iy) * dlat, (pi[1] + x0 - ix) * dlon)
    return {"peak": peak, "center": center, "offset": off,
            "snr": (peak - base) / max(noise, 1e-6)}


def _sediment(ds, lat: float, lng: float) -> float:
    latv = ds.variables["lat"]
    lonv = ds.variables["lon"]
    z = ds.variables["z"]
    iy = int(round((lat - float(latv[0])) / (float(latv[1]) - float(latv[0]))))
    ix = int(round((lng - float(lonv[0])) / (float(lonv[1]) - float(lonv[0]))))
    iy = min(max(0, iy), z.shape[0] - 1)
    ix = min(max(0, ix), z.shape[1] - 1)
    return float(z[iy, ix])


def _mag(arr, lat: float, lng: float, half: float = 0.15) -> dict:
    rows, cols = arr.shape
    dlat = 180.0 / rows
    dlon = 360.0 / cols
    iy = int(round((90.0 - lat) / dlat))
    ix = int(round((lng + 180.0) / dlon))
    n = int(round(half / abs(dlat)))
    y0, y1 = max(0, iy - n), min(rows, iy + n + 1)
    x0, x1 = max(0, ix - n), min(cols, ix + n + 1)
    patch = arr[y0:y1, x0:x1]
    if patch.size == 0:
        return {"ptp": 0.0, "max_abs": 0.0, "offset": 9.0}
    base = float(np.median(patch))
    ptp = float(np.max(patch) - np.min(patch))
    pi = np.unravel_index(np.argmax(np.abs(patch - base)), patch.shape)
    off = math.hypot((pi[0] + y0 - iy) * dlat, (pi[1] + x0 - ix) * dlon)
    return {"ptp": ptp, "max_abs": float(np.max(np.abs(patch))), "offset": off}


def main() -> None:
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        """SELECT * FROM candidates c
           WHERE NOT EXISTS (SELECT 1 FROM evidence e
                             WHERE e.feature_id=c.feature_id AND e.stage='sonar')
             AND (c.catalog_km IS NULL OR c.catalog_km > 10)"""
    )]
    con.close()
    print(f"candidates {len(rows):,}", flush=True)

    v34 = netCDF4.Dataset(DATA_DIR / "curv_34.1.nc")
    sediment = netCDF4.Dataset(DATA_DIR / "globsed" / "GlobSed-v3.nc")
    with rasterio.open(DATA_DIR / "emag2v3_f32.tif") as ds:
        mag = ds.read(1)
    plate = json.loads((DATA_DIR / "catalogs" / "plate_boundaries.geojson").read_text())
    lines = []
    for feat in plate.get("features", []):
        geo = feat.get("geometry") or {}
        coords = geo.get("coordinates") or []
        if geo.get("type") == "LineString":
            lines.append(LineString(coords))
        elif geo.get("type") == "MultiLineString":
            lines.extend(LineString(part) for part in coords)
    tree = STRtree(lines) if lines else None

    out = []
    for i, r in enumerate(rows, 1):
        lat, lng = float(r["lat"]), float(r["lng"])
        v = _vgg(v34, lat, lng)
        sed = _sediment(sediment, lat, lng)
        if tree is not None:
            idx = int(tree.nearest(Point(lng, lat)))
            plate_km = float(lines[idx].distance(Point(lng, lat)) * 111.0)
        else:
            plate_km = 9999.0
        m = _mag(mag, lat, lng)
        vgg_ok = v["peak"] >= 12.0 and v["offset"] <= RADIUS_DEG
        sed_ok = sed < 500.0
        plate_ok = plate_km > 50.0
        mag_ok = m["ptp"] >= 15.0 and m["offset"] <= RADIUS_DEG
        out.append({
            "feature_id": r["feature_id"], "lat": lat, "lng": lng,
            "tier": r["tier"], "score": r["score"], "height_m": r["height"],
            "catalog_km": r["catalog_km"],
            "vgg_peak_e": round(v["peak"], 1), "vgg_center_e": round(v["center"], 1),
            "vgg_offset_deg": round(v["offset"], 3), "vgg_snr": round(v["snr"], 1),
            "vgg_ok": vgg_ok,
            "sed_m": round(sed, 1), "sed_ok": sed_ok,
            "plate_km": round(plate_km, 1), "plate_ok": plate_ok,
            "mag_ptp_nt": round(m["ptp"], 1), "mag_max_abs_nt": round(m["max_abs"], 1),
            "mag_offset_deg": round(m["offset"], 3), "mag_ok": mag_ok,
            "clean": bool(vgg_ok and sed_ok and plate_ok and mag_ok),
        })
        if i % 500 == 0:
            print(f"  {i}/{len(rows)}", flush=True)

    fields = list(out[0].keys())
    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out)
    summary = {
        "population": len(out),
        "vgg_ok": sum(1 for r in out if r["vgg_ok"]),
        "sed_ok": sum(1 for r in out if r["sed_ok"]),
        "plate_ok": sum(1 for r in out if r["plate_ok"]),
        "mag_ok": sum(1 for r in out if r["mag_ok"]),
        "clean": sum(1 for r in out if r["clean"]),
        "tiers": {t: sum(1 for r in out if r["tier"] == t) for t in ("A", "B", "C")},
    }
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
