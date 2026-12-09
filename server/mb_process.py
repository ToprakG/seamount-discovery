"""Process a downloaded raw multibeam survey with MB-System.

The first target is NCEI survey SOJN07MV (SeaBeam 2000, MB-System format 41)
near candidate sm-a00ffd8ed9dd.  The script builds a datalist, runs mbinfo and
mbgrid, converts the GMT grid to XYZ, and measures the candidate footprint with
the same relief / offset / valid-fraction rules used elsewhere.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np

from .state import DATA_DIR

RADIUS_KM = 15.0


def _run(cmd: list[str], cwd: Path, stdout_path: Path | None = None) -> str:
    if stdout_path is not None:
        with stdout_path.open("w") as fh:
            subprocess.run(cmd, cwd=cwd, check=True, stdout=fh, stderr=subprocess.STDOUT, text=True)
        return ""
    r = subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)
    return r.stdout


def _hav(lat: float, lng: float, lat2: np.ndarray, lng2: np.ndarray) -> np.ndarray:
    p1 = math.radians(lat)
    p2 = np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lng2 - lng)
    h = np.sin(dp / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def measure_xyz(xyz: Path, lat: float, lng: float, height: float) -> dict:
    data = np.loadtxt(xyz)
    if data.ndim != 2 or data.shape[1] < 3:
        return {"status": "no_data", "reason": "empty grid"}
    lon, la, z = data[:, 0], data[:, 1], data[:, 2]
    dist = _hav(lat, lng, la, lon)
    near = (np.isfinite(z) & (z < 0) & (dist <= RADIUS_KM))
    total = dist <= RADIUS_KM
    out = {
        "base_m": None, "summit_m": None, "relief_m": None,
        "relief_ratio": None, "peak_offset_km": None,
        "valid_fraction": round(float(near.sum()) / max(1, int(total.sum())), 3),
        "cells_15km": int(total.sum()),
        "status": "no_data", "reason": "",
    }
    if near.sum() < 10:
        out["reason"] = "fewer than 10 valid soundings within 15 km"
        return out
    ring = near & (dist >= 0.6 * RADIUS_KM) & (dist <= 0.95 * RADIUS_KM)
    base = float(np.median(z[ring if ring.sum() > 10 else near]))
    # z is elevation (negative); the shallowest valid cell is the summit.
    zz = np.where(near, z, -np.inf)
    idx = int(np.argmax(zz))
    summit = float(zz[idx])
    relief = summit - base
    offset = float(dist[idx])
    ratio = relief / height if height else 0.0
    out.update({
        "base_m": round(base, 1), "summit_m": round(summit, 1),
        "relief_m": round(relief, 1), "relief_ratio": round(ratio, 2),
        "peak_offset_km": round(offset, 1),
    })
    ok = (relief >= 300.0 and 0.4 <= ratio <= 4.0
          and offset / 111.0 <= 0.08 and out["valid_fraction"] >= 0.2)
    out["status"] = "sonar_confirmed" if ok else "rejected_shape"
    if not ok:
        reasons = []
        if relief < 300:
            reasons.append("relief < 300 m")
        if not (0.4 <= ratio <= 4.0):
            reasons.append("relief/height outside 0.4-4")
        if offset / 111.0 > 0.08:
            reasons.append("peak offset > 0.08 deg")
        if out["valid_fraction"] < 0.2:
            reasons.append("valid fraction < 0.2")
        out["reason"] = "; ".join(reasons)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--survey", default=str(DATA_DIR / "raw_mbes" / "SOJN07MV"))
    ap.add_argument("--feature", default="sm-a00ffd8ed9dd")
    ap.add_argument("--lat", type=float, default=-38.41991)
    ap.add_argument("--lng", type=float, default=149.91163)
    ap.add_argument("--height", type=float, default=540.0)
    ap.add_argument("--region", default="149.55/150.25/-38.85/-38.05")
    ap.add_argument("--spacing", type=float, default=100.0)
    ap.add_argument("--format", type=int, default=32, help="MB-System input format id")
    args = ap.parse_args()

    survey = Path(args.survey)
    files = [p for p in sorted(survey.iterdir())
             if p.is_file() and re.fullmatch(r"SBedit\.97apr1[0-6]", p.name)]
    if not files:
        raise SystemExit(f"no SBedit files in {survey}")
    datalist = survey / "sojn.mb-1"
    datalist.write_text("\n".join(f"{p.resolve()} {args.format} 1.0" for p in files) + "\n")
    out_base = (survey / "mbgrid_out").resolve()

    print("mbinfo...", flush=True)
    info = _run(["mbinfo", "-I", str(datalist.resolve())], survey)
    (survey / "mbinfo.txt").write_text(info)
    print(info[:800], flush=True)

    print("mbgrid...", flush=True)
    _run(["mbgrid", "-I", str(datalist.resolve()), "-O", str(out_base),
          "-R", args.region, "-E", str(args.spacing), "-A2", "-N"], survey)

    grid = next(iter(sorted(survey.glob("mbgrid_out.*"))), None)
    if grid is None:
        raise SystemExit("mbgrid produced no grid")
    xyz = survey / "mbgrid_out.xyz"
    _run(["gmt", "grd2xyz", str(grid.resolve()), "-s"], survey, stdout_path=xyz)

    result = measure_xyz(xyz, args.lat, args.lng, args.height)
    result = {"feature_id": args.feature, "survey": survey.name,
              "grid": str(grid), **result}
    with (survey / "measurement.json").open("w") as fh:
        json.dump(result, fh, indent=2)
    with (survey / "measurement.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(result.keys()))
        w.writeheader()
        w.writerow(result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
