"""Validate the radial fit against the 264 measured audit patches.

Writes data/candidates/audit_fit.csv and prints a comparison of the legacy
max-minus-min measurement and the robust radial fit.
"""

from __future__ import annotations

import csv
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from .sonar_confirm import ncei_patch
from .sonar_fit import fit_patch

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
AUDIT = CAND / "audit_ocean_1500.csv"
OUT = CAND / "audit_fit.csv"


def wilson(k: int, n: int, z: float = 1.959964):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))


def limit(h: float) -> float:
    return max(2.0, 3.6 * h / 1000.0) + 2.6


def work(row: dict) -> dict:
    lat, lng = float(row["lat"]), float(row["lng"])
    out = {"feature_id": row["feature_id"], "lat": lat, "lng": lng,
           "height_m": float(row["height"]), "legacy_relief": row.get("relief_m"),
           "legacy_offset_deg": row.get("peak_offset_deg")}
    try:
        arr = ncei_patch(lat, lng, half=0.15)
        fit = fit_patch(arr, lat, 0.15)
    except Exception as exc:
        out["error"] = repr(exc)[:80]
        return out
    if not fit:
        out["error"] = "no_fit"
        return out
    out.update(fit)
    return out


def main() -> None:
    rows = [r for r in csv.DictReader(AUDIT.open()) if r.get("measured") == "True"]
    done = {}
    if OUT.exists():
        for r in csv.DictReader(OUT.open()):
            done[r["feature_id"]] = r
    todo = [r for r in rows if r["feature_id"] not in done]
    print(f"{len(rows)} measured; {len(done)} cached; {len(todo)} to fit", flush=True)

    results = dict(done)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(work, r): r for r in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            res = fut.result()
            results[res["feature_id"]] = res
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    fields = ["feature_id", "lat", "lng", "height_m", "legacy_relief", "legacy_offset_deg",
              "base_m", "relief_fit_m", "sigma_km", "radius_km", "offset_km",
              "rms_m", "n_valid", "valid_fraction", "fit_ok", "error"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(results.get(r["feature_id"], {}))

    fit_rows = [results[r["feature_id"]] for r in rows
                if results.get(r["feature_id"], {}).get("relief_fit_m")]
    diffs = [float(r["relief_fit_m"]) - float(r["legacy_relief"] or 0) for r in fit_rows]
    offs = [float(r["offset_km"]) - float(r["legacy_offset_deg"] or 0) * 111.0
            for r in fit_rows]
    print(f"fits {len(fit_rows)}/{len(rows)}")
    if diffs:
        print("relief diff: median %.1f m, p10 %.1f, p90 %.1f" % (
            np.median(diffs), np.percentile(diffs, 10), np.percentile(diffs, 90)))
        print("offset diff: median %.2f km, p10 %.2f, p90 %.2f" % (
            np.median(offs), np.percentile(offs, 10), np.percentile(offs, 90)))

    # decisions under the fit
    def fit_ok(r):
        if not r.get("relief_fit_m"):
            return False
        h = float(r["height_m"])
        relief = float(r["relief_fit_m"])
        ratio = relief / h if h else 0
        return (relief >= 300 and 0.4 <= ratio <= 4.0
                and float(r["offset_km"]) <= limit(h)
                and float(r["valid_fraction"] or 0) >= 0.2)

    k = sum(1 for r in fit_rows if fit_ok(r))
    lo, hi = wilson(k, len(fit_rows))
    print(f"fit precision {k}/{len(fit_rows)} = {k/len(fit_rows):.3f} CI {lo}-{hi}")


if __name__ == "__main__":
    main()
