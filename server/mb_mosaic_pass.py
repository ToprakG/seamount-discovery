"""Measure the mosaic-covered rows in the rebuilt queue.

These candidates are not sonar-confirmed, but the NCEI mosaic covers them. A
patch measurement is faster and cleaner than a raw download.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from .sonar_confirm import _decide, measure, ncei_patch

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
QUEUE = CAND / "raw_queue_v2.csv"
DONE = CAND / "mb_batch_results.csv"
OUT = CAND / "mb_mosaic_results.csv"
SUMMARY = CAND / "mb_mosaic_results.json"


def main() -> None:
    queue = [r for r in csv.DictReader(QUEUE.open()) if r["action"] == "measure_mosaic"]
    done = {r["feature_id"] for r in csv.DictReader(DONE.open())} if DONE.exists() else set()
    rows = []
    for r in queue:
        fid = r["feature_id"]
        if fid in done:
            continue
        lat, lng = float(r["lat"]), float(r["lng"])
        height = float(r["height_m"] or 0)
        rec = {"feature_id": fid, "survey": "NCEI mosaic", "platform": "NCEI",
               "status": "no_data", "relief_m": None, "peak_offset_km": None,
               "valid_fraction": None, "reason": "", "error": ""}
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
                    "peak_offset_km": (round(float(m["peak_offset_deg"]) * 111.0, 1)
                                       if m.get("peak_offset_deg") is not None else None),
                    "valid_fraction": m.get("valid_fraction"),
                    "reason": m.get("reason", ""),
                })
        except Exception as exc:
            rec["error"] = repr(exc)[:120]
        rows.append(rec)
        print(f"  {fid} {rec['status']} relief={rec['relief_m']} "
              f"off={rec['peak_offset_km']}", flush=True)

    fields = ["feature_id", "survey", "platform", "status", "relief_m",
              "peak_offset_km", "valid_fraction", "reason", "error"]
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
