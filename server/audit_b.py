"""Census of the 15 Tier-B candidates in the non-sonar pool.

The 300-row random audit is overwhelmingly Tier C (the population is 99.8% C).
This companion census measures every Tier-B candidate with no sonar evidence so
the tier-specific precision is not lost in the random draw.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .random_audit import Basins, _band_label, measure_one
from .state import DATA_DIR
from .verification import GmrtCoverage

CAND = DATA_DIR / "candidates"
FIELDS = ["feature_id", "lat", "lng", "basin", "lat_band", "stratum", "N_h", "n_h",
          "weight", "tier", "score", "height", "catalog_km", "ncei_data_fraction",
          "gmrt_coverage", "csb_coverage", "nearest_track_km", "survey_id", "platform",
          "download_url", "file_count", "n_surveys", "provider", "sonar_status",
          "measured", "confirmed", "relief_m", "peak_offset_deg", "valid_fraction", "error"]


def main() -> None:
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        """SELECT c.* FROM candidates c
           WHERE c.tier='B'
             AND NOT EXISTS (SELECT 1 FROM evidence e
                             WHERE e.feature_id=c.feature_id AND e.stage='sonar')
             AND (c.catalog_km IS NULL OR c.catalog_km > 10)"""
    )]
    con.close()
    print(f"B population {len(rows)}", flush=True)
    basins = Basins()
    for r in rows:
        r["_basin"] = basins.at(float(r["lat"]), float(r["lng"]))
        r["_band"] = _band_label(float(r["lat"]))
        r["_stratum"] = f"{r['_basin']} | {r['_band']}"
        r["_N_h"] = len(rows)
        r["_n_h"] = len(rows)
        r["_weight"] = 1.0

    gmrt = GmrtCoverage()
    with ThreadPoolExecutor(max_workers=6) as pool:
        out = list(pool.map(lambda r: measure_one(r, gmrt), rows))

    with open(CAND / "audit_b_census.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    print("status", Counter(r["sonar_status"] for r in out))
    print("measured", sum(1 for r in out if r["measured"]),
          "confirmed", sum(1 for r in out if r["confirmed"]))
    for r in out:
        if r["measured"]:
            print(r["feature_id"], r["lat"], r["lng"], "ncei", r["ncei_data_fraction"],
                  "track", r["nearest_track_km"], r["sonar_status"],
                  "relief", r["relief_m"], "off", r["peak_offset_deg"])

    summary = {
        "population": len(rows),
        "measured": sum(1 for r in out if r["measured"]),
        "confirmed": sum(1 for r in out if r["confirmed"]),
        "coverage": sum(1 for r in out if (r["ncei_data_fraction"] or 0) >= 0.05),
    }
    (CAND / "audit_b_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
