"""Measure raw-queue candidates from the NCEI multibeam mosaic, without downloads.

Many queue entries already sit inside the NCEI mosaic. For those, a direct patch
measurement is faster and cleaner than downloading a large raw survey. This pass
skips candidates that are already in `mb_batch_results.csv` and writes
`mb_patch_results.csv` for a later merge.

Run after any raw MB-System batch has finished, so the two writers do not race.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from .sonar_confirm import _decide, measure, ncei_patch

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
QUEUE = CAND / "raw_survey_queue_b.csv"
DONE = CAND / "mb_batch_results.csv"
OUT = CAND / "mb_patch_results.csv"
SUMMARY = CAND / "mb_patch_results.json"


def main() -> None:
    queue = list(csv.DictReader(QUEUE.open()))
    done = {r["feature_id"] for r in csv.DictReader(DONE.open())} if DONE.exists() else set()

    coverage = {}
    p = CAND / "crossmatched.jsonl"
    if p.exists():
        for line in p.open():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("verification") or {}
            coverage[r["feature_id"]] = v.get("ncei_coverage_fraction") or 0.0

    rows = []
    for r in queue:
        fid = r["feature_id"]
        if fid in done or coverage.get(fid, 0.0) < 0.05:
            continue
        lat, lng = float(r["lat"]), float(r["lng"])
        height = float(r.get("height_m") or 0)
        rec = {
            "feature_id": fid, "survey": "NCEI mosaic", "platform": "NCEI",
            "nearest_track_km": r.get("nearest_track_km"), "file_count": 0,
            "format": "mosaic", "status": "no_data", "error": "", "reason": "",
            "relief_m": None, "relief_ratio": None, "peak_offset_km": None,
            "valid_fraction": None, "base_m": None, "summit_m": None,
        }
        try:
            arr = ncei_patch(lat, lng)
            m = measure(arr, lat, lng, 0.15)
            if not m.get("ok"):
                rec["reason"] = m.get("reason", "no_data")
            else:
                m["height_m"] = height
                m = _decide(m)
                rec.update({
                    "status": m.get("sonar_status", "rejected_shape"),
                    "relief_m": m.get("relief_m"),
                    "relief_ratio": m.get("relief_ratio"),
                    "peak_offset_km": (round(float(m["peak_offset_deg"]) * 111.0, 1)
                                       if m.get("peak_offset_deg") is not None else None),
                    "valid_fraction": m.get("valid_fraction"),
                    "base_m": m.get("base_m"),
                    "summit_m": m.get("summit_m"),
                    "reason": m.get("reason", ""),
                })
        except Exception as exc:
            rec["error"] = repr(exc)[:120]
        rows.append(rec)

    fields = ["feature_id", "survey", "platform", "nearest_track_km", "file_count",
              "format", "status", "base_m", "summit_m", "relief_m", "relief_ratio",
              "peak_offset_km", "valid_fraction", "error", "reason"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    summary = {
        "candidates": len(rows),
        "status": dict(Counter(r["status"] for r in rows)),
        "confirmed": [r["feature_id"] for r in rows if r["status"] == "sonar_confirmed"],
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
