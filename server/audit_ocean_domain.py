"""Recompute the random-audit precision on the ocean domain.

The 1,500-candidate audit was drawn from the 9,442-row "non-sonar" pool before
the land mask was applied. That pool is 82% land, so the published 3.6% direct
coverage is diluted by cells that cannot have sonar data. This script repeats
the estimator on the 1,701-row ocean pool and reports the offset sensitivity of
the confirmation rule.

Inputs are the published audit artifacts; nothing is re-fetched.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT = CAND / "audit_ocean_domain.json"


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))


def main() -> None:
    ocean = {r["feature_id"] for r in csv.DictReader((CAND / "global_geophysics_ocean.csv").open())}
    sample = list(csv.DictReader((CAND / "random_audit_sample.csv").open()))
    results = {}
    for line in (CAND / "random_audit_results.jsonl").open():
        if line.strip():
            row = json.loads(line)
            results[row["feature_id"]] = row

    rows = [results[r["feature_id"]] for r in sample if r["feature_id"] in ocean]
    measured = [r for r in rows if r.get("measured")]
    confirmed = [r for r in measured if r.get("confirmed")]

    w_ocean = sum(float(r["weight"]) for r in sample if r["feature_id"] in ocean)
    w_meas = sum(float(r["weight"]) for r in measured)
    w_conf = sum(float(r["weight"]) for r in confirmed)

    n, m, k = len(rows), len(measured), len(confirmed)
    low, high = wilson(k, m)
    precision = k / m if m else 0.0
    weighted_precision = w_conf / w_meas if w_meas else 0.0

    offset_sensitivity = {}
    for thr in (0.02, 0.03, 0.04, 0.05, 0.06, 0.08):
        kk = sum(
            1
            for r in measured
            if r.get("confirmed") and float(r.get("peak_offset_deg") or 9) <= thr
        )
        lo, hi = wilson(kk, m)
        offset_sensitivity[f"{thr:.2f}"] = {
            "km": round(thr * 111.0, 1),
            "confirmed": kk,
            "precision": round(kk / m, 4) if m else None,
            "wilson95": [lo, hi],
        }

    relief_sensitivity = {}
    for rmin in (300, 400, 500, 600, 800):
        kk = sum(
            1
            for r in measured
            if r.get("confirmed") and float(r.get("relief_m") or 0) >= rmin
        )
        relief_sensitivity[str(rmin)] = round(kk / m, 4) if m else None

    payload = {
        "population": {
            "published_non_sonar_pool": 9442,
            "ocean_pool": len(ocean),
            "audit_sample": len(sample),
            "audit_sample_ocean": n,
            "audit_sample_land": len(sample) - n,
        },
        "ocean_domain": {
            "measured": m,
            "confirmed": k,
            "coverage": round(m / n, 4) if n else None,
            "precision": round(precision, 4),
            "wilson95": [low, high],
            "design_weighted_precision": round(weighted_precision, 4),
            "weighted_ocean_population": round(w_ocean, 1),
            "weighted_candidates_with_coverage": round(w_meas, 1),
            "expected_confirmed_unweighted": round(w_meas * precision, 1),
            "expected_confirmed_weighted": round(w_meas * weighted_precision, 1),
            "expected_confirmed_range": [
                round(w_meas * low, 1),
                round(w_meas * high, 1),
            ],
        },
        "offset_sensitivity": offset_sensitivity,
        "relief_sensitivity": relief_sensitivity,
        "note": (
            "Land rows are not a valid target for sonar verification. The published "
            "3.6% coverage is a whole-pool rate; the ocean-domain rate is ~22%. "
            "The headline ~89 estimate survives, but its published derivation does not."
        ),
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
