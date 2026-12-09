"""Measure the GA and NIWA regional matches without new downloads.

GA is a regional bathymetry MapServer; NIWA is the MPI NZ bathymetry contour
MapServer in NZTM2000.  Both are sampled on a 9x9 local grid and measured with
the same relief / offset / valid-fraction rules.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from pyproj import Transformer

from .state import DATA_DIR

GA = ("https://services.ga.gov.au/gis/rest/services/Bathymetry_Topography/"
      "MapServer/identify")
NIWA = ("https://geospatial.mpi.govt.nz/portal/rest/services/MARINE/"
        "Marine_Bathymetry/MapServer/identify")
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.5)"}
RADIUS_KM = 15.0


def _json(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            return json.loads(r.read())
    except Exception:
        return None


def _hav(lat: float, lng: float, lat2: np.ndarray, lng2: np.ndarray) -> np.ndarray:
    p1 = math.radians(lat)
    p2 = np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lng2 - lng)
    h = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def ga_sample(lat: float, lng: float) -> tuple[list[float], list[float], list[float]]:
    half = 0.12
    pts = [(lat + dy, lng + dx) for dy in np.linspace(-half, half, 9)
           for dx in np.linspace(-half, half, 9)]

    def one(pair):
        la, lo = pair
        p = {
            "geometry": f"{lo},{la}", "geometryType": "esriGeometryPoint", "sr": "4326",
            "layers": "all", "tolerance": "2",
            "mapExtent": f"{lo - 0.2},{la - 0.2},{lo + 0.2},{la + 0.2}",
            "imageDisplay": "400,400,96", "returnGeometry": "false", "f": "json",
        }
        d = _json(GA + "?" + urllib.parse.urlencode(p))
        if not d or not d.get("results"):
            return None
        raw = d["results"][0].get("attributes", {}).get("Stretch.Pixel Value")
        try:
            return (la, lo, float(raw))
        except (TypeError, ValueError):
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        vals = [v for v in pool.map(one, pts) if v]
    return [v[0] for v in vals], [v[1] for v in vals], [v[2] for v in vals]


def niwa_sample(lat: float, lng: float) -> tuple[list[float], list[float], list[float]]:
    tr = Transformer.from_crs(4326, 3994, always_xy=True)
    x0, y0 = tr.transform(lng, lat)
    pts = [(x0 + dx, y0 + dy) for dy in np.linspace(-20000, 20000, 9)
           for dx in np.linspace(-20000, 20000, 9)]

    def one(pair):
        x, y = pair
        p = {
            "geometry": f"{x},{y}", "geometryType": "esriGeometryPoint", "sr": "3994",
            "layers": "all", "tolerance": "5",
            "mapExtent": f"{x0 - 50000},{y0 - 50000},{x0 + 50000},{y0 + 50000}",
            "imageDisplay": "400,400,96", "returnGeometry": "false", "f": "json",
        }
        d = _json(NIWA + "?" + urllib.parse.urlencode(p))
        if not d or not d.get("results"):
            return None
        attrs = d["results"][0].get("attributes", {})
        try:
            depth = float(attrs.get("Depth"))
        except (TypeError, ValueError):
            return None
        lon, la = tr.transform(x, y, direction="INVERSE")
        return (la, lon, -depth)

    with ThreadPoolExecutor(max_workers=12) as pool:
        vals = [v for v in pool.map(one, pts) if v]
    return [v[0] for v in vals], [v[1] for v in vals], [v[2] for v in vals]


def measure(lat: float, lng: float, height: float,
            la: list[float], lo: list[float], z: list[float]) -> dict:
    out = {"base_m": None, "summit_m": None, "relief_m": None,
           "relief_ratio": None, "peak_offset_km": None,
           "valid_fraction": None, "status": "no_data", "reason": ""}
    if not z:
        out["reason"] = "no regional samples"
        return out
    la_a, lo_a, z_a = np.array(la), np.array(lo), np.array(z, dtype=float)
    dist = _hav(lat, lng, la_a, lo_a)
    valid = (dist <= RADIUS_KM) & np.isfinite(z_a) & (z_a < 0)
    out["valid_fraction"] = round(float(valid.sum()) / max(1, int((dist <= RADIUS_KM).sum())), 3)
    if valid.sum() < 8:
        out["reason"] = "fewer than 8 valid soundings within 15 km"
        return out
    ring = valid & (dist >= 0.6 * RADIUS_KM) & (dist <= 0.95 * RADIUS_KM)
    base = float(np.median(z_a[ring if ring.sum() > 5 else valid]))
    idx = int(np.argmax(np.where(valid, z_a, -np.inf)))
    summit = float(z_a[idx])
    relief = summit - base
    offset = float(dist[idx])
    ratio = relief / height if height else 0.0
    out.update({"base_m": round(base, 1), "summit_m": round(summit, 1),
                "relief_m": round(relief, 1), "relief_ratio": round(ratio, 2),
                "peak_offset_km": round(offset, 1)})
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
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    rows = list(csv.DictReader((DATA_DIR / "candidates" / "regional_coverage.csv").open(encoding="utf-8")))
    out = []
    for r in rows:
        fid = r["feature_id"]
        has_ga = r.get("ga_m") not in (None, "", "None")
        has_niwa = (r.get("niwa_n") or "0") not in ("", "0")
        if not has_ga and not has_niwa:
            continue
        c = con.execute("SELECT lat,lng,height FROM candidates WHERE feature_id=?", (fid,)).fetchone()
        if not c:
            continue
        lat, lng, height = float(c["lat"]), float(c["lng"]), float(c["height"] or 0)
        for source, sampler in (("ga", ga_sample), ("niwa", niwa_sample)):
            if source == "ga" and not has_ga:
                continue
            if source == "niwa" and not has_niwa:
                continue
            try:
                la, lo, z = sampler(lat, lng)
                m = measure(lat, lng, height, la, lo, z)
            except Exception as exc:
                m = {"status": "error", "reason": repr(exc)[:120]}
            out.append({"feature_id": fid, "source": source, "lat": lat, "lng": lng,
                        "height_m": height, **m})
            print(fid, source, m.get("status"), m.get("relief_m"),
                  m.get("peak_offset_km"), m.get("valid_fraction"), flush=True)
    con.close()
    fields = ["feature_id", "source", "lat", "lng", "height_m", "base_m", "summit_m",
              "relief_m", "relief_ratio", "peak_offset_km", "valid_fraction", "status", "reason"]
    with open(DATA_DIR / "candidates" / "regional_measurements_ga_niwa.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    summary = {"candidates": len(out),
               "confirmed": sum(1 for r in out if r.get("status") == "sonar_confirmed"),
               "rejected": sum(1 for r in out if r.get("status") == "rejected_shape"),
               "no_data": sum(1 for r in out if r.get("status") == "no_data"),
               "rows": out}
    (DATA_DIR / "candidates" / "regional_measurements_ga_niwa_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    print({k: summary[k] for k in ("candidates", "confirmed", "rejected", "no_data")})


if __name__ == "__main__":
    main()
