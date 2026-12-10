"""Ocean-only audit: 1,500 samples from the 1,701-candidate ocean pool.

The 2026-12-08 audit drew from the 9,442-row pool, which is 83% land. This
script repeats the design on the ocean domain only, reuses direct-NCEI
measurements from the earlier run where possible, and reports both the legacy
confirmation rule and the radius-aware rule.

Outputs:
  data/candidates/audit_ocean_1500.csv
  data/candidates/audit_ocean_1500.json
  data/candidates/audit_ocean_1500_results.jsonl
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from .random_audit import Basins, _band_label, _try_ncei, allocate, wilson
from .sonar_confirm import measure
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
OCEAN = CAND / "global_geophysics_ocean.csv"
OLD_CACHE = CAND / "random_audit_results.jsonl"
OUT_CSV = CAND / "audit_ocean_1500.csv"
OUT_JSON = CAND / "audit_ocean_1500.json"
OUT_CACHE = CAND / "audit_ocean_1500_results.jsonl"


def rules_ok(m: dict, height: float) -> tuple[bool, bool, str]:
    relief = float(m.get("relief_m") or 0.0)
    ratio = relief / height if height else 0.0
    offset_km = float(m.get("peak_offset_deg") or 9.0) * 111.0
    literal_limit = max(2.0, 1.5 * 2.4 * (height / 1000.0))
    kernel_limit = literal_limit + 2.6
    reasons = []
    if relief < 300.0:
        reasons.append("relief < 300 m")
    if not (0.4 <= ratio <= 4.0):
        reasons.append("relief/height outside 0.4-4")
    if float(m.get("valid_fraction") or 0.0) < 0.2:
        reasons.append("valid fraction < 0.2")
    base = not reasons
    literal = base and offset_km <= literal_limit
    kernel = base and offset_km <= kernel_limit
    if base and not literal:
        reasons.append(f"offset {offset_km:.1f} > {literal_limit:.1f} km")
        if kernel:
            reasons[-1] += f"; inside kernel limit {kernel_limit:.1f} km"
    return literal, kernel, "; ".join(reasons)


def measure_one(row: dict) -> dict:
    lat, lng = float(row["lat"]), float(row["lng"])
    height = float(row.get("height") or 0.0)
    frac, m, err = _try_ncei(lat, lng)
    base = {
        **row,
        "basin": row["_basin"],
        "lat_band": row["_band"],
        "stratum": row["_stratum"],
        "N_h": row["_N_h"],
        "n_h": row["_n_h"],
        "weight": row["_weight"],
        "ncei_data_fraction": round(frac, 3),
        "provider": "ncei" if m else "",
        "measured": bool(m),
        "error": err,
        "relief_m": None,
        "peak_offset_deg": None,
        "valid_fraction": None,
        "confirmed_legacy": False,
        "confirmed_strict": False,
        "confirmed_kernel": False,
        "strict_reason": "",
    }
    if not m:
        return base
    m = dict(m)
    m["height_m"] = height
    from .sonar_confirm import _decide

    m = _decide(m)
    literal, kernel, reason = rules_ok(m, height)
    base.update(
        {
            "relief_m": m.get("relief_m"),
            "peak_offset_deg": m.get("peak_offset_deg"),
            "valid_fraction": m.get("valid_fraction"),
            "relief_ratio": m.get("relief_ratio"),
            "sonar_status": m.get("sonar_status"),
            "confirmed_legacy": m.get("sonar_status") == "sonar_confirmed",
            "confirmed_strict": literal,
            "confirmed_kernel": kernel,
            "strict_reason": reason,
        }
    )
    return base


def weighted(rows: list[dict], key: str) -> float | None:
    den = sum(float(r["weight"]) for r in rows)
    if den <= 0:
        return None
    num = sum(float(r["weight"]) for r in rows if r.get(key))
    return num / den


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=20261206)
    args = ap.parse_args()

    pop = []
    for r in csv.DictReader(OCEAN.open()):
        r["height"] = r.get("height_m")
        pop.append(r)
    print(f"ocean population {len(pop)}", flush=True)

    basins = Basins()
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in pop:
        b = basins.at(float(row["lat"]), float(row["lng"]))
        band = _band_label(float(row["lat"]))
        key = f"{b} | {band}"
        row["_basin"] = b
        row["_band"] = band
        row["_stratum"] = key
        groups[key].append(row)

    counts = {k: len(v) for k, v in groups.items()}
    alloc = allocate(counts, args.n)
    rng = random.Random(args.seed)
    sample = []
    for key, n_h in sorted(alloc.items()):
        if n_h <= 0:
            continue
        chosen = rng.sample(groups[key], n_h)
        for row in chosen:
            row["_N_h"] = counts[key]
            row["_n_h"] = n_h
            row["_weight"] = counts[key] / n_h
        sample.extend(chosen)
    print(f"sample {len(sample)} across {len(counts)} strata", flush=True)

    cache: dict[str, dict] = {}
    for src in (OLD_CACHE, OUT_CACHE):
        if not src.exists():
            continue
        for line in src.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("provider") == "ncei" and r.get("measured"):
                h = float(r.get("height") or 0.0)
                literal, kernel, reason = rules_ok(r, h)
                r["confirmed_legacy"] = bool(r.get("confirmed_legacy", r.get("confirmed")))
                r["confirmed_strict"] = literal
                r["confirmed_kernel"] = kernel
                r["strict_reason"] = reason
                cache[r["feature_id"]] = r
    print(f"reusable direct-NCEI cache {len(cache)}", flush=True)

    todo = [r for r in sample if r["feature_id"] not in cache]
    print(f"{len(todo)} to measure", flush=True)

    results = dict(cache)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(measure_one, row): row for row in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                res = fut.result()
            except Exception as exc:
                row = futures[fut]
                res = {**row, "basin": row["_basin"], "lat_band": row["_band"],
                       "stratum": row["_stratum"], "N_h": row["_N_h"], "n_h": row["_n_h"],
                       "weight": row["_weight"], "ncei_data_fraction": 0.0,
                       "provider": "", "measured": False, "confirmed_legacy": False,
                       "confirmed_strict": False, "error": repr(exc)[:120]}
            results[res["feature_id"]] = res
            with OUT_CACHE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, separators=(",", ":"), default=str) + "\n")
            if i % 25 == 0:
                print(f"  {i}/{len(todo)} · {time.time() - t0:.0f}s", flush=True)

    rows = [results[r["feature_id"]] for r in sample if r["feature_id"] in results]
    fields = ["feature_id", "lat", "lng", "basin", "lat_band", "stratum", "N_h", "n_h",
              "weight", "tier", "score", "height", "catalog_km", "ncei_data_fraction",
              "provider", "measured", "relief_m", "peak_offset_deg", "valid_fraction",
              "relief_ratio", "sonar_status", "confirmed_legacy", "confirmed_strict",
              "confirmed_kernel", "strict_reason", "error"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    measured = [r for r in rows if r.get("measured")]
    legacy = [r for r in measured if r.get("confirmed_legacy")]
    strict = [r for r in measured if r.get("confirmed_strict")]
    kernel = [r for r in measured if r.get("confirmed_kernel")]
    wl = wilson(len(legacy), len(measured))
    ws = wilson(len(strict), len(measured))
    wk = wilson(len(kernel), len(measured))
    payload = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "design": {
            "population": len(pop),
            "sample": len(sample),
            "strata": len(counts),
            "seed": args.seed,
            "measurement": "direct NCEI multibeam only; no GMRT fallback",
        },
        "coverage": {
            "measured": len(measured),
            "coverage": round(len(measured) / len(sample), 4),
        },
        "legacy_rule": {
            "confirmed": len(legacy),
            "precision": round(len(legacy) / len(measured), 4) if measured else None,
            "wilson95": [wl["low"], wl["high"]] if wl else None,
            "weighted_precision": round(weighted(measured, "confirmed_legacy"), 4),
        },
        "strict_rule": {
            "confirmed": len(strict),
            "precision": round(len(strict) / len(measured), 4) if measured else None,
            "wilson95": [ws["low"], ws["high"]] if ws else None,
            "weighted_precision": round(weighted(measured, "confirmed_strict"), 4),
            "rule": "offset_km <= max(2.0, 1.5*2.4*H_km)",
        },
        "kernel_rule": {
            "confirmed": len(kernel),
            "precision": round(len(kernel) / len(measured), 4) if measured else None,
            "wilson95": [wk["low"], wk["high"]] if wk else None,
            "weighted_precision": round(weighted(measured, "confirmed_kernel"), 4),
            "rule": "offset_km <= max(2.0, 1.5*2.4*H_km) + 2.6",
            "note": "Recommended: one detection kernel of positional slack.",
        },
        "recommended_rule": "kernel_rule",
        "note": (
            "Ocean domain only. The 2026-12-08 whole-pool audit is retained for "
            "provenance; use this file for precision claims."
        ),
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
