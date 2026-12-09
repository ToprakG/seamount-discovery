"""Unbiased, stratified audit of the non-sonar candidate pool.

The 30% sonar-subset precision is biased: sonar coverage is not random.  This
module draws a random sample from the 9,442 candidates that have no sonar
evidence, stratified by ocean basin and 30-degree latitude band, and measures
each one with the same direct NCEI multibeam check used by the pipeline.

Outcomes:
  * NCEI patch with valid soundings -> measured, direct multibeam
  * NCEI absent, GMRT patch        -> measured, predicted-bathymetry caveat
  * neither                        -> no_data, excluded from precision

The headline number is the direct-NCEI true-positive rate with a Wilson 95%
confidence interval.  A design-weighted rate and stratified bootstrap interval
are also reported.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sqlite3
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import shapefile
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from .raw_queue import query as track_query
from .sonar_confirm import _decide, gmrt_patch, measure, ncei_patch
from .state import DATA_DIR
from .verification import CsbTracklines, GmrtCoverage

CAND = DATA_DIR / "candidates"
BASIN_SHP = DATA_DIR / "catalogs" / "ne_marine" / "ne_10m_geography_marine_polys.shp"
POP_SQL = """
SELECT c.* FROM candidates c
WHERE NOT EXISTS (SELECT 1 FROM evidence e
                  WHERE e.feature_id = c.feature_id AND e.stage = 'sonar')
  AND (c.catalog_km IS NULL OR c.catalog_km > 10)
"""
BANDS = [(-90, -60), (-60, -30), (-30, 0), (0, 30), (30, 60), (60, 90)]
RADIUS_KM = 10.0
PATCH_HALF = 0.15


def _band_label(lat: float) -> str:
    for lo, hi in BANDS:
        if lo <= lat < hi or (hi == 90 and lat >= 90):
            def fmt(v: float) -> str:
                if v == 0:
                    return "0"
                return f"{abs(int(v))}{'S' if v < 0 else 'N'}"
            return f"{fmt(lo)}-{fmt(hi)}"
    return "unknown"


def _clean_basin(name: str) -> str:
    n = (name or "").strip().replace(" Ocean", "")
    return n.title() if n else "Unknown"


class Basins:
    """Natural Earth marine polygons, restricted to the seven ocean basins."""

    def __init__(self, path: Path = BASIN_SHP):
        self.polys = []
        self.names = []
        if not path.exists():
            return
        reader = shapefile.Reader(str(path))
        for shp, rec in zip(reader.shapes(), reader.records()):
            d = rec.as_dict()
            if str(d.get("featurecla", "")).lower() != "ocean":
                continue
            try:
                geom = shape(shp.__geo_interface__)
                if not geom.is_valid:
                    geom = geom.buffer(0)
                if geom.is_empty:
                    continue
                self.polys.append(geom)
                self.names.append(_clean_basin(d.get("name", "")))
            except Exception:
                continue
        self.tree = STRtree(self.polys) if self.polys else None

    def at(self, lat: float, lng: float) -> str:
        if self.tree is None:
            return "Unknown"
        p = Point(lng, lat)
        for i in self.tree.query(p):
            if self.polys[int(i)].covers(p):
                return self.names[int(i)]
        i = int(self.tree.nearest(p))
        return self.names[i] if self.names else "Unknown"


def wilson(k: int, n: int, z: float = 1.96) -> dict | None:
    if n <= 0:
        return None
    p = k / n
    den = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return {"rate": round(p, 4), "low": round(max(0.0, centre - half), 4),
            "high": round(min(1.0, centre + half), 4)}


def allocate(counts: dict[str, int], n: int, minimum: int = 2) -> dict[str, int]:
    """Proportional allocation with a floor of `minimum` per non-empty stratum."""
    total = sum(counts.values())
    if n >= total:
        return dict(counts)
    quotas = {h: n * v / total for h, v in counts.items()}
    alloc = {h: min(counts[h], max(min(counts[h], minimum), int(math.floor(quotas[h]))))
             for h in counts}
    while sum(alloc.values()) < n:
        choices = [h for h in counts if alloc[h] < counts[h]]
        if not choices:
            break
        h = max(choices, key=lambda x: (quotas[x] - alloc[x], counts[x]))
        alloc[h] += 1
    while sum(alloc.values()) > n:
        choices = [h for h in counts if alloc[h] > min(counts[h], minimum)]
        if not choices:
            break
        h = min(choices, key=lambda x: (alloc[x] - quotas[x], -counts[x]))
        alloc[h] -= 1
    return alloc


def _valid_fraction(arr: np.ndarray) -> float:
    if arr is None or arr.size == 0:
        return 0.0
    return float((np.isfinite(arr) & (arr < 0)).mean())


def _try_ncei(lat: float, lng: float) -> tuple[float, dict | None, str]:
    err = ""
    for attempt in range(2):
        try:
            arr = ncei_patch(lat, lng, half=PATCH_HALF)
            frac = _valid_fraction(arr)
            if frac >= 0.05:
                m = measure(arr, lat, lng, PATCH_HALF)
                if m.get("ok"):
                    m["provider"] = "ncei"
                    return frac, m, ""
            return frac, None, ""
        except Exception as exc:
            err = f"ncei:{repr(exc)[:90]}"
            time.sleep(0.4 * (attempt + 1))
    return 0.0, None, err


def _try_gmrt(lat: float, lng: float) -> tuple[float, dict | None, str]:
    try:
        arr, geo = gmrt_patch(lat, lng, half=PATCH_HALF)
        frac = _valid_fraction(arr)
        if frac >= 0.05:
            m = measure(arr, lat, lng, PATCH_HALF, geo)
            if m.get("ok"):
                m["provider"] = "gmrt"
                m["provider_note"] = "GMRT topo may include predicted bathymetry"
                return frac, m, ""
        return frac, None, ""
    except Exception as exc:
        return 0.0, None, f"gmrt:{repr(exc)[:90]}"


def measure_one(row: dict, gmrt: GmrtCoverage) -> dict:
    lat, lng = float(row["lat"]), float(row["lng"])
    gmrt_cov = gmrt.coverage_fraction(lat, lng, RADIUS_KM)
    ncei_frac, ncei_m, err = _try_ncei(lat, lng)
    provider = ""
    status = "no_data"
    m = None
    if ncei_m is not None:
        m = dict(ncei_m)
        m["height_m"] = float(row.get("height") or 0.0)
        m = _decide(m)
        provider = "ncei"
        status = m.get("sonar_status", "rejected_shape")
    else:
        if (gmrt_cov or 0.0) >= 0.05:
            _, gmrt_m, gerr = _try_gmrt(lat, lng)
            if gerr:
                err = (err + " " + gerr).strip()
            if gmrt_m is not None:
                m = dict(gmrt_m)
                m["height_m"] = float(row.get("height") or 0.0)
                m = _decide(m)
                provider = "gmrt"
                status = m.get("sonar_status", "rejected_shape")
    try:
        csb = CsbTracklines(timeout=6).coverage_fraction(lat, lng, RADIUS_KM)
    except Exception:
        csb = None
    try:
        nearest, surveys = track_query(lat, lng, pad=0.30, geom=True)
    except Exception:
        nearest, surveys = None, []
    survey = surveys[0] if surveys else {}
    measured = status in ("sonar_confirmed", "rejected_shape") and provider in ("ncei", "gmrt")
    return {
        **row,
        "basin": row.get("_basin"),
        "lat_band": row.get("_band"),
        "stratum": row.get("_stratum"),
        "N_h": row.get("_N_h"),
        "n_h": row.get("_n_h"),
        "weight": row.get("_weight"),
        "ncei_data_fraction": round(ncei_frac, 3),
        "gmrt_coverage": None if gmrt_cov is None else round(gmrt_cov, 3),
        "csb_coverage": None if csb is None else round(csb, 4),
        "nearest_track_km": None if nearest is None else round(nearest, 1),
        "survey_id": survey.get("SURVEY_ID") or "",
        "platform": survey.get("PLATFORM") or "",
        "download_url": survey.get("DOWNLOAD_URL") or "",
        "file_count": survey.get("FILE_COUNT") or "",
        "n_surveys": len(surveys),
        "provider": provider,
        "sonar_status": status,
        "measured": measured,
        "confirmed": status == "sonar_confirmed",
        "relief_m": None if not m else m.get("relief_m"),
        "peak_offset_deg": None if not m else m.get("peak_offset_deg"),
        "valid_fraction": None if not m else m.get("valid_fraction"),
        "error": err,
    }


def _weighted_rate(rows: list[dict]) -> float | None:
    num = sum(float(r["weight"]) * int(bool(r["confirmed"])) for r in rows)
    den = sum(float(r["weight"]) for r in rows)
    return None if den <= 0 else num / den


def _stratified_bootstrap(rows: list[dict], reps: int = 2000, seed: int = 20261206) -> list[float] | None:
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by[r["stratum"]].append(r)
    if not by:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(reps):
        num = den = 0.0
        for group in by.values():
            for _ in range(len(group)):
                r = group[rng.randrange(len(group))]
                num += float(r["weight"]) * int(bool(r["confirmed"]))
                den += float(r["weight"])
        if den > 0:
            vals.append(num / den)
    if not vals:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def _summarize(rows: list[dict], population: int) -> dict:
    direct = [r for r in rows if r["provider"] == "ncei" and r["measured"]]
    gmrt = [r for r in rows if r["provider"] == "gmrt" and r["measured"]]
    combined = direct + gmrt
    k = sum(1 for r in direct if r["confirmed"])
    kg = sum(1 for r in gmrt if r["confirmed"])
    n = len(direct)
    ng = len(gmrt)
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "population": population,
        "sample": len(rows),
        "strata": len({r["stratum"] for r in rows}),
        "coverage": {
            "ncei_data": sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05),
            "ncei_data_fraction": round(sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)), 4),
            "gmrt_footprint": sum(1 for r in rows if (r["gmrt_coverage"] or 0) >= 0.05),
            "gmrt_footprint_fraction": round(sum(1 for r in rows if (r["gmrt_coverage"] or 0) >= 0.05) / max(1, len(rows)), 4),
            "csb_hit": sum(1 for r in rows if (r["csb_coverage"] or 0) > 0),
            "track_within_15km": sum(1 for r in rows if r["nearest_track_km"] is not None and r["nearest_track_km"] <= 15),
            "track_within_5km": sum(1 for r in rows if r["nearest_track_km"] is not None and r["nearest_track_km"] <= 5),
            "no_data": sum(1 for r in rows if r["sonar_status"] == "no_data"),
            "errors": sum(1 for r in rows if r["error"]),
        },
        "direct_ncei": {
            "measured": n,
            "confirmed": k,
            "precision": None if n == 0 else round(k / n, 4),
            "wilson": wilson(k, n),
            "weighted_precision": _weighted_rate(direct),
            "weighted_bootstrap": _stratified_bootstrap(direct),
        },
        "gmrt": {
            "measured": ng,
            "confirmed": kg,
            "precision": None if ng == 0 else round(kg / ng, 4),
            "wilson": wilson(kg, ng),
            "weighted_precision": _weighted_rate(gmrt),
        },
        "combined": {
            "measured": len(combined),
            "confirmed": k + kg,
            "precision": None if not combined else round((k + kg) / len(combined), 4),
            "wilson": wilson(k + kg, len(combined)),
            "weighted_precision": _weighted_rate(combined),
            "weighted_bootstrap": _stratified_bootstrap(combined),
        },
        "projection": {
            "non_sonar_pool": population,
            "direct_rate": None if n == 0 else round(k / n, 4),
            "direct_coverage_fraction": round(sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)), 4),
            "expected_with_direct_coverage": round(sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)) * population),
            "naive_all_pool": None if n == 0 else round(k / n * population),
            "naive_all_pool_range": None if n == 0 or not wilson(k, n) else [
                round(wilson(k, n)["low"] * population),
                round(wilson(k, n)["high"] * population),
            ],
            "coverage_conditioned_confirmed": None if n == 0 else round(
                sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)) * population * (k / n)),
            "coverage_conditioned_range": None if n == 0 or not wilson(k, n) else [
                round(sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)) * population * wilson(k, n)["low"]),
                round(sum(1 for r in rows if (r["ncei_data_fraction"] or 0) >= 0.05) / max(1, len(rows)) * population * wilson(k, n)["high"]),
            ],
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=20261206)
    ap.add_argument("--out", default=str(CAND / "random_audit_sample.csv"))
    ap.add_argument("--summary", default=str(CAND / "random_audit_summary.json"))
    ap.add_argument("--cache", default=str(CAND / "random_audit_results.jsonl"))
    args = ap.parse_args()

    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    pop = [dict(r) for r in con.execute(POP_SQL)]
    con.close()
    if not pop:
        raise SystemExit("empty population")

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

    print(f"population {len(pop):,}; sample {len(sample)}; strata {len(counts)}", flush=True)
    gmrt = GmrtCoverage()
    cache: dict[str, dict] = {}
    cache_path = Path(args.cache)
    if cache_path.exists():
        for line in cache_path.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
                cache[r["feature_id"]] = r
            except Exception:
                continue
    todo = [r for r in sample if r["feature_id"] not in cache]
    print(f"{len(cache)} cached, {len(todo)} to measure", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(measure_one, row, gmrt): row for row in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                res = fut.result()
            except Exception as exc:
                row = futures[fut]
                res = {**row, "basin": row.get("_basin"), "lat_band": row.get("_band"),
                       "stratum": row.get("_stratum"), "N_h": row.get("_N_h"),
                       "n_h": row.get("_n_h"), "weight": row.get("_weight"),
                       "ncei_data_fraction": 0.0, "gmrt_coverage": None,
                       "csb_coverage": None, "nearest_track_km": None,
                       "provider": "", "sonar_status": "error", "measured": False,
                       "confirmed": False, "error": repr(exc)[:120]}
            cache[res["feature_id"]] = res
            with cache_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, separators=(",", ":"), default=str) + "\n")
            if i % 10 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    rows = [cache[r["feature_id"]] for r in sample if r["feature_id"] in cache]
    fields = ["feature_id", "lat", "lng", "basin", "lat_band", "stratum", "N_h", "n_h",
              "weight", "tier", "score", "height", "catalog_km", "ncei_data_fraction",
              "gmrt_coverage", "csb_coverage", "nearest_track_km", "survey_id", "platform",
              "download_url", "file_count", "n_surveys", "provider", "sonar_status",
              "measured", "confirmed", "relief_m", "peak_offset_deg", "valid_fraction", "error"]
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    summary = _summarize(rows, len(pop))
    Path(args.summary).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    strata_fields = ["stratum", "N_h", "n_h", "weight", "measured", "confirmed",
                     "ncei_measured", "ncei_confirmed", "track15", "csb_hits"]
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by[r["stratum"]].append(r)
    with open(CAND / "random_audit_strata.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=strata_fields)
        w.writeheader()
        for key in sorted(by):
            g = by[key]
            w.writerow({"stratum": key, "N_h": g[0]["N_h"], "n_h": g[0]["n_h"],
                        "weight": round(g[0]["weight"], 2), "measured": sum(r["measured"] for r in g),
                        "confirmed": sum(r["confirmed"] for r in g),
                        "ncei_measured": sum(1 for r in g if r["provider"] == "ncei" and r["measured"]),
                        "ncei_confirmed": sum(1 for r in g if r["provider"] == "ncei" and r["confirmed"]),
                        "track15": sum(1 for r in g if r["nearest_track_km"] is not None and r["nearest_track_km"] <= 15),
                        "csb_hits": sum(1 for r in g if (r["csb_coverage"] or 0) > 0)})
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
