"""Re-score the 35-candidate review set with the radius-aware offset rule.

The review set mixes five sources. This script joins each candidate to its
best available measurement and applies the same rule used for the 152 sonar
confirmations:

    offset_km <= max(2.0, 1.5*2.4*H_km) + 2.6

The +2.6 km term is one detection kernel (sigma = 1.4 arcmin). Without it, the
rule rejects real edifices whose gravity and sonar peaks differ by 3-5 km.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .rescore_offset import limit_kernel, score

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT = CAND / "review_set_35_rescored.csv"
SUMMARY = CAND / "review_set_35_rescored.json"

DEG_KM = 111.0


def load_heights() -> dict[str, float]:
    from .rescore_offset import load_heights as _h

    return _h()


def main() -> None:
    heights = load_heights()
    measurements: dict[str, dict] = {}

    # Finalists
    final_ids = {r["feature_id"] for r in csv.DictReader((CAND / "final_15.csv").open())}
    for r in csv.DictReader((CAND / "final_review.csv").open()):
        if r["feature_id"] not in final_ids:
            continue
        off_raw = float(r["sonar_offset_deg"]) if r.get("sonar_offset_deg") else None
        # Some finalist rows store offset in metres, others in degrees.
        offset_km = None
        if off_raw is not None:
            offset_km = off_raw / 1000.0 if off_raw > 1.0 else off_raw * DEG_KM
        measurements[r["feature_id"]] = {
            "provider": r.get("sonar_provider") or "multibeam",
            "height": float(r.get("height_m") or heights.get(r["feature_id"]) or 0),
            "relief": float(r["sonar_relief_m"]) if r.get("sonar_relief_m") else None,
            "offset": offset_km,
            "valid": float(r["sonar_valid"]) if r.get("sonar_valid") else None,
        }

    # Direct patches fetched for finalists missing an offset in final_review
    p = CAND / "finalist_patch_fill.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "provider": "NCEI multibeam",
                "height": float(r["height_m"]),
                "relief": float(r["relief_m"]),
                "offset": float(r["peak_offset_deg"]) * DEG_KM,
                "valid": float(r["valid_fraction"]),
            }

    # Audit survivors
    for r in csv.DictReader((CAND / "audit_survivors.csv").open()):
        measurements[r["feature_id"]] = {
            "provider": "NCEI multibeam",
            "height": float(heights.get(r["feature_id"]) or 0),
            "relief": float(r["relief_m"]) if r.get("relief_m") else None,
            "offset": (float(r["peak_offset_deg"]) * DEG_KM
                       if r.get("peak_offset_deg") else None),
            "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
        }

    # MB-System
    q = {}
    for r in csv.DictReader((CAND / "raw_survey_queue_b.csv").open()):
        q[r["feature_id"]] = float(r.get("height_m") or 0)
    for r in csv.DictReader((CAND / "mb_batch_results.csv").open()):
        if r.get("status") != "sonar_confirmed":
            continue
        measurements[r["feature_id"]] = {
            "provider": "MB-System",
            "height": q.get(r["feature_id"]) or heights.get(r["feature_id"]) or 0,
            "relief": float(r["relief_m"]) if r.get("relief_m") else None,
            "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
            "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
        }

    # GA / NIWA
    p = CAND / "regional_measurements_ga_niwa.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "provider": "GA/NIWA",
                "height": float(r.get("height_m") or 0),
                "relief": float(r["relief_m"]) if r.get("relief_m") else None,
                "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
                "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
            }

    # EMODnet
    p = CAND / "regional_measurements.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "provider": "EMODnet",
                "height": float(r.get("height_m") or 0),
                "relief": float(r["relief_m"]) if r.get("relief_m") else None,
                "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
                "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
            }

    # Fallback: sonar_confirm measurements for finalists not in final_survivors
    p = CAND / "sonar_confirmed.jsonl"
    if p.exists():
        for line in p.open():
            if not line.strip():
                continue
            r = json.loads(line)
            m = r.get("sonar_check") or {}
            if m.get("sonar_status") != "sonar_confirmed" or r["feature_id"] in measurements:
                continue
            measurements[r["feature_id"]] = {
                "provider": m.get("provider") or "multibeam",
                "height": float(r.get("height") or heights.get(r["feature_id"]) or 0),
                "relief": float(m["relief_m"]) if m.get("relief_m") else None,
                "offset": (float(m["peak_offset_deg"]) * DEG_KM
                           if m.get("peak_offset_deg") is not None else None),
                "valid": m.get("valid_fraction"),
            }

    rows = []
    for r in csv.DictReader((CAND / "review_set_35.csv").open()):
        fid = r["feature_id"]
        m = measurements.get(fid)
        if not m or m.get("relief") is None or m.get("offset") is None or not m.get("height"):
            rows.append({
                "source": r.get("source"), "feature_id": fid, "provider": "",
                "height_m": None, "relief_m": r.get("relief_m") or None,
                "offset_km": r.get("offset_km") or None, "limit_km": None,
                "literal_status": "insufficient", "kernel_status": "insufficient",
                "new_status": "insufficient", "reason": "no joined measurement",
            })
            continue
        literal, kernel, reason = score(m["relief"], m["offset"], m.get("valid"), m["height"])
        rows.append({
            "source": r.get("source"), "feature_id": fid, "provider": m["provider"],
            "height_m": round(m["height"], 1), "relief_m": round(m["relief"], 1),
            "offset_km": round(m["offset"], 1),
            "limit_km": round(limit_kernel(m["height"]), 1),
            "literal_status": "pass" if literal else "reject",
            "kernel_status": "pass" if kernel else "reject",
            "new_status": "pass" if kernel else "reject",
            "reason": reason,
        })

    fields = ["source", "feature_id", "provider", "height_m", "relief_m", "offset_km",
              "limit_km", "literal_status", "kernel_status", "new_status", "reason"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    summary = {
        "total": len(rows),
        "pass": sum(1 for r in rows if r["new_status"] == "pass"),
        "reject": sum(1 for r in rows if r["new_status"] == "reject"),
        "insufficient": sum(1 for r in rows if r["new_status"] == "insufficient"),
        "by_source": {},
    }
    for src in sorted({r["source"] for r in rows}):
        sub = [r for r in rows if r["source"] == src]
        summary["by_source"][src] = {
            "total": len(sub),
            "pass": sum(1 for r in sub if r["new_status"] == "pass"),
            "reject": sum(1 for r in sub if r["new_status"] == "reject"),
            "insufficient": sum(1 for r in sub if r["new_status"] == "insufficient"),
        }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
