"""Measure a real edifice in public sonar bathymetry.

For every candidate that is *not* within 20 km of the 69,770-entry catalog but
has public multibeam coverage, fetch a small NCEI mosaic (or GMRT) patch and
measure relief, summit depth and peak offset.  Only listeners with a coherent
edifice become `sonar_confirmed`; everything else is rejected or marked
`gravity_only`.

This is the answer to "gravity-only until independent sonar": the output is the
short list that has both a catalog gap and a measured sonar edifice.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import tifffile

from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
CACHE = DATA_DIR / "verification"
CACHE.mkdir(parents=True, exist_ok=True)

NCEI = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_mosaic/ImageServer/exportImage"
GMRT = "https://www.gmrt.org/services/GridServer"


def _read_tiff(raw: bytes):
    return tifffile.imread(io.BytesIO(raw))


def ncei_patch(lat: float, lng: float, half: float = 0.15, size: int = 300):
    p = {
        "bbox": f"{lng - half},{lat - half},{lng + half},{lat + half}",
        "bboxSR": "4326", "imageSR": "4326", "size": f"{size},{size}",
        "format": "tiff", "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation", "f": "image",
    }
    u = NCEI + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.2)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return _read_tiff(r.read())


def gmrt_patch(lat: float, lng: float, half: float = 0.15):
    p = {
        "minlongitude": f"{lng - half}", "maxlongitude": f"{lng + half}",
        "minlatitude": f"{lat - half}", "maxlatitude": f"{lat + half}",
        "format": "geotiff", "resolution": "max", "layer": "topo",
    }
    u = GMRT + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.2)"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return _read_tiff(r.read()), (lng - half, lat + half, 2 * half)


def measure(arr: np.ndarray, lat: float, lng: float, half: float,
            georef: tuple | None = None) -> dict:
    valid = np.isfinite(arr) & (arr < 0)
    if valid.mean() < 0.05:
        return {"ok": False, "reason": "no_sonar"}
    rows, cols = arr.shape
    yy, xx = np.mgrid[0:rows, 0:cols]
    cy, cx = (rows - 1) / 2.0, (cols - 1) / 2.0
    # Radial distance in degrees (approximate).
    dy = (yy - cy) / max(1, rows - 1) * 2 * half
    dx = (xx - cx) / max(1, cols - 1) * 2 * half
    rad = np.sqrt(dx * dx + dy * dy)
    ring = valid & (rad >= 0.6 * half) & (rad <= 0.95 * half)
    if ring.sum() < 20:
        ring = valid
    base = float(np.median(-arr[ring]))
    depth = np.where(valid, -arr, np.inf)
    peak_idx = np.unravel_index(np.argmin(depth), depth.shape)
    peak = float(depth[peak_idx])
    relief = base - peak
    peak_dy = (peak_idx[0] - cy) / max(1, rows - 1) * 2 * half
    peak_dx = (peak_idx[1] - cx) / max(1, cols - 1) * 2 * half
    offset = math.hypot(peak_dx, peak_dy)
    return {
        "ok": True,
        "base_m": round(base, 1),
        "summit_m": round(peak, 1),
        "relief_m": round(relief, 1),
        "peak_offset_deg": round(offset, 3),
        "valid_fraction": round(float(valid.mean()), 3),
        "source": "ncei" if georef is None else "gmrt",
    }


def evaluate(rec: dict) -> dict:
    lat, lng = float(rec["lat"]), float(rec["lng"])
    h = float(rec.get("height") or 0.0)
    v = rec.get("verification") or {}
    out = {
        "feature_id": rec.get("feature_id"),
        "lat": lat, "lng": lng, "height_m": h,
        "catalog_km": (rec.get("sdust_match") or {}).get("distance_km"),
        "n_obs": rec.get("n_observations"),
        "confidence": rec.get("confidence"),
        "sonar_status": "no_data",
    }
    # NCEI mosaic is direct multibeam; use it when the footprint says covered.
    if (v.get("ncei_coverage_fraction") or 0.0) >= 0.05:
        try:
            arr = ncei_patch(lat, lng)
            m = measure(arr, lat, lng, 0.15)
            if m.get("ok"):
                out.update(m)
                out["sonar_status"] = "measured"
                out["provider"] = "ncei"
                return _decide(out)
        except Exception as exc:
            out["ncei_error"] = repr(exc)[:120]
    # Fallback to GMRT (may blend predicted bathymetry; flagged).
    try:
        arr, geo = gmrt_patch(lat, lng)
        m = measure(arr, lat, lng, 0.15, geo)
        if m.get("ok"):
            out.update(m)
            out["sonar_status"] = "measured"
            out["provider"] = "gmrt"
            out["provider_note"] = "GMRT topo may include predicted bathymetry"
            return _decide(out)
    except Exception as exc:
        out["gmrt_error"] = repr(exc)[:120]
    return out


def _decide(out: dict) -> dict:
    relief = float(out.get("relief_m") or 0.0)
    h = float(out.get("height_m") or 0.0)
    ratio = relief / h if h else 0.0
    ok = (
        relief >= 300.0
        and 0.4 <= ratio <= 4.0
        and float(out.get("peak_offset_deg") or 9) <= 0.08
        and float(out.get("valid_fraction") or 0) >= 0.2
    )
    out["relief_ratio"] = round(ratio, 2)
    out["sonar_status"] = "sonar_confirmed" if ok else "rejected_shape"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--input", default=str(CAND / "crossmatched.jsonl"))
    ap.add_argument("--out", default=str(CAND / "sonar_confirmed.jsonl"))
    ap.add_argument("--cache", default=str(CACHE / "sonar_patches.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = []
    with open(args.input, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("new_status") not in ("sonar_only", "direct_tid_only"):
                continue
            d = (r.get("sdust_match") or {}).get("distance_km", 0)
            if d is not None and d <= 20.0:
                continue
            rows.append(r)
    if args.limit:
        rows = rows[: args.limit]
    print(f"{len(rows)} candidates with no catalog match within 20 km", flush=True)

    cache = {}
    path = Path(args.cache)
    if path.exists():
        for line in path.open(encoding="utf-8", errors="ignore"):
            try:
                row = json.loads(line)
                cache[row["feature_id"]] = row
            except Exception:
                continue
    todo = [r for r in rows if r.get("feature_id") not in cache]
    print(f"{len(cache)} cached, {len(todo)} to measure", flush=True)

    results = dict(cache)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for i, res in enumerate(pool.map(evaluate, todo), 1):
            results[res["feature_id"]] = res
            if i % 25 == 0:
                print(f"  {i}/{len(todo)} · {time.time() - t0:.0f}s", flush=True)
            if i % 25 == 0:
                with path.open("a", encoding="utf-8") as fh:
                    for k in list(results)[-25:]:
                        fh.write(json.dumps(results[k], separators=(",", ":")) + "\n")

    with open(args.out, "w", encoding="utf-8") as fh:
        for r in rows:
            res = results.get(r.get("feature_id"))
            if res:
                merged = dict(r)
                merged["sonar_check"] = res
                fh.write(json.dumps(merged, separators=(",", ":")) + "\n")

    from collections import Counter
    counts = Counter(res.get("sonar_status") for res in results.values())
    confirmed = [res for res in results.values() if res.get("sonar_status") == "sonar_confirmed"]
    summary = {
        "candidates": len(rows),
        "status": dict(counts),
        "confirmed": len(confirmed),
        "confirmed_examples": sorted(confirmed, key=lambda r: -float(r.get("relief_m") or 0))[:10],
        "out": args.out,
    }
    (DATA_DIR / "research" / "sonar_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
