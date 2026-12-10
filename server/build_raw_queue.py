"""Rebuild the raw-survey queue with dedup and a coverage-first action.

Actions:
  * skip_confirmed  - the candidate is already sonar-confirmed elsewhere
  * skip_done       - already processed by the MB-System batch
  * measure_mosaic  - inside the NCEI multibeam mosaic; patch it, do not download
  * targeted_pull   - large raw survey; sample files near the candidate
  * download        - small raw survey; normal batch

Output: data/candidates/raw_queue_v2.csv + summary JSON.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT = CAND / "raw_queue_v2.csv"
SUMMARY = CAND / "raw_queue_v2.json"
LARGE_FILES = 200


def main() -> None:
    queue = list(csv.DictReader((CAND / "raw_survey_queue_b.csv").open()))

    done = {}
    p = CAND / "mb_batch_results.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            done[r["feature_id"]] = r.get("status", "")

    confirmed = set()
    p = CAND / "sonar_confirmed.jsonl"
    if p.exists():
        for line in p.open():
            if not line.strip():
                continue
            r = json.loads(line)
            if (r.get("sonar_check") or {}).get("sonar_status") == "sonar_confirmed":
                confirmed.add(r["feature_id"])

    coverage = {}
    p = CAND / "crossmatched.jsonl"
    if p.exists():
        for line in p.open():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("verification") or {}
            coverage[r["feature_id"]] = float(v.get("ncei_coverage_fraction") or 0.0)

    rows = []
    for r in queue:
        fid = r["feature_id"]
        files = int(r.get("file_count") or 0)
        cov = coverage.get(fid, 0.0)
        if done.get(fid) == "sonar_confirmed" or fid in confirmed:
            action = "skip_confirmed"
        elif fid in done:
            action = "skip_done"
        elif cov >= 0.05:
            action = "measure_mosaic"
        elif files > LARGE_FILES:
            action = "targeted_pull"
        else:
            action = "download"
        rows.append({
            **r,
            "ncei_coverage_fraction": round(cov, 3),
            "action": action,
            "priority": round(
                float(r.get("score") or 0)
                * max(0.1, 1.0 - float(r.get("nearest_track_km") or 99) / 50.0)
                * min(2.0, 1.0 + float(r.get("catalog_gap_km") or 0) / 100.0),
                3,
            ),
        })

    rows.sort(key=lambda r: (r["action"], -r["priority"]))
    fields = list(queue[0].keys()) + ["ncei_coverage_fraction", "action", "priority"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    counts = Counter(r["action"] for r in rows)
    summary = {
        "input": len(queue),
        "actions": dict(counts),
        "confirmed_removed": counts.get("skip_confirmed", 0) + counts.get("skip_done", 0),
        "mosaic_covered": counts.get("measure_mosaic", 0),
        "targeted": counts.get("targeted_pull", 0),
        "direct_download": counts.get("download", 0),
        "large_file_threshold": LARGE_FILES,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
