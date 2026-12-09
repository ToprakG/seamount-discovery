"""Verification uplift for the experiment sample.

Reads ``data/research/experiments.json``, selects the same positive and
negative candidates that the ablation used, and asks the live verification
stack (GMRT + NCEI footprints + GEBCO TID) whether public sonar already covers
them.  The residual "novel" rate on expected-negative provinces is the number
that matters: it is the false-positive load left after verification.

    PYTHONPATH=src .venv/bin/python -m server.verify_experiments
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .experiments import BASE, gate_decision
from .state import RESEARCH_DIR
from .verification import Verifier


def pick(features, lat, lng):
    passing = [f for f in features if gate_decision(f, BASE)[0]]
    if not passing:
        return None
    return max(
        passing,
        key=lambda f: max(0.0, f["r2"]) * max(0.0, f["center_fraction"])
        * f["circularity"] / max(1.0, f["aspect"]),
    )


def bucket(v) -> str:
    if v.status in ("direct_tid", "sonar_covered"):
        return "already_surveyed"
    if v.status == "pending":
        return "pending"
    return "novel"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(RESEARCH_DIR / "experiments.json"))
    ap.add_argument("--out", default=str(RESEARCH_DIR / "experiments_verification.json"))
    ap.add_argument("--radius-km", type=float, default=10.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-dcdb", action="store_true", help="skip the IHO DCDB trackline layer")
    args = ap.parse_args()

    data = json.loads(open(args.input, encoding="utf-8").read())
    positives = []
    for p in data["positives"]:
        f = p.get("feature")
        if f and gate_decision(f, BASE)[0]:
            positives.append((p["lat"], p["lng"], p.get("province", "charted")))
    negatives = []
    for n in data["negatives"]:
        f = pick(n["features"], n["lat"], n["lng"])
        if f is not None:
            negatives.append((f["lat"], f["lon"], n["province"]))

    verifier = Verifier(use_tid=True, local_sonar=False, use_dcdb=not args.skip_dcdb)
    points = [("pos",) + p for p in positives] + [("neg",) + n for n in negatives]
    print(f"verifying {len(positives)} positives + {len(negatives)} negatives", flush=True)

    def run(item):
        kind, lat, lng, province = item
        v = verifier.verify(lat, lng, args.radius_km)
        return {
            "kind": kind,
            "lat": lat,
            "lng": lng,
            "province": province,
            "status": v.status,
            "bucket": bucket(v),
            "tid_direct": v.tid_direct_fraction,
            "sonar": v.sonar_coverage_fraction,
            "dcdb": v.dcdb_coverage_fraction,
        }

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(run, points), 1):
            results.append(row)
            if i % 25 == 0:
                print(f"  {i}/{len(points)}", flush=True)

    def summarize(rows):
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["bucket"]] = counts.get(r["bucket"], 0) + 1
        total = len(rows)
        return {
            "n": total,
            "counts": counts,
            "already_surveyed_rate": round(counts.get("already_surveyed", 0) / total, 3) if total else None,
            "novel_rate": round(counts.get("novel", 0) / total, 3) if total else None,
        }

    neg_rows = [r for r in results if r["kind"] == "neg"]
    pos_rows = [r for r in results if r["kind"] == "pos"]
    provinces: dict[str, dict] = {}
    for r in neg_rows:
        row = provinces.setdefault(r["province"], {"n": 0, "already_surveyed": 0, "novel": 0, "pending": 0})
        row["n"] += 1
        row[r["bucket"]] += 1
    for row in provinces.values():
        row["residual_novel_rate"] = round(row["novel"] / row["n"], 3) if row["n"] else None

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "radius_km": args.radius_km,
        "positives": summarize(pos_rows),
        "negatives": summarize(neg_rows),
        "negative_provinces": provinces,
        "note": (
            "already_surveyed = GEBCO TID 10-17 at >=1 of 5 points or "
            "GMRT/NCEI/DCDB footprint coverage >=5%; "
            "novel = no public sonar and no direct TID at this radius; "
            "pending = no coverage layer answered."
        ),
    }
    open(args.out, "w", encoding="utf-8").write(json.dumps({"summary": summary, "results": results}, indent=2))
    print(json.dumps(summary, indent=2))
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
