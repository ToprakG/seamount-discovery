"""Combine the random Tier-C audit with the Tier-B census.

The 1,500-sample audit can contain a few Tier-B rows by chance; those are
excluded here and the 15-row Tier-B census is used instead.  The headline
precision uses direct NCEI measurements only.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter

from .random_audit import wilson
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"


def main() -> None:
    raw_c = list(csv.DictReader((CAND / "random_audit_sample.csv").open(encoding="utf-8")))
    c = [r for r in raw_c if r["tier"] == "C"]
    b = list(csv.DictReader((CAND / "audit_b_census.csv").open(encoding="utf-8")))

    c_direct = [r for r in c if r["provider"] == "ncei" and r["measured"] == "True"]
    c_conf = [r for r in c_direct if r["confirmed"] == "True"]
    b_direct = [r for r in b if r["provider"] == "ncei" and r["measured"] == "True"]
    b_conf = [r for r in b_direct if r["confirmed"] == "True"]

    w = wilson(len(c_conf) + len(b_conf), len(c_direct) + len(b_direct))
    c_cov = sum(1 for r in c if float(r["ncei_data_fraction"] or 0) >= 0.05)
    b_cov = sum(1 for r in b if float(r["ncei_data_fraction"] or 0) >= 0.05)
    c_prec = len(c_conf) / len(c_direct) if c_direct else 0.0
    b_prec = len(b_conf) / len(b_direct) if b_direct else 0.0

    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    tiers = dict(con.execute(
        """SELECT tier, COUNT(*) FROM candidates c
           WHERE NOT EXISTS (SELECT 1 FROM evidence e
                             WHERE e.feature_id=c.feature_id AND e.stage='sonar')
             AND (c.catalog_km IS NULL OR c.catalog_km > 10)
           GROUP BY tier"""
    ).fetchall())
    con.close()
    n_c = tiers.get("C", 9427)
    n_b = tiers.get("B", 15)
    population = sum(tiers.values())

    covered = c_cov / len(c) * n_c + b_cov
    expected_confirmed = (c_cov / len(c) * n_c) * c_prec + b_cov * b_prec
    summary = {
        "population": population,
        "population_tiers": tiers,
        "sample": len(c) + len(b),
        "sample_tiers": {"C": len(c), "B": len(b)},
        "direct_measured": len(c_direct) + len(b_direct),
        "direct_confirmed": len(c_conf) + len(b_conf),
        "direct_precision": w,
        "c_random": {"n": len(c), "measured": len(c_direct), "confirmed": len(c_conf),
                     "precision": wilson(len(c_conf), len(c_direct)),
                     "coverage": round(c_cov / len(c), 4)},
        "b_census": {"n": len(b), "measured": len(b_direct), "confirmed": len(b_conf),
                     "precision": wilson(len(b_conf), len(b_direct)),
                     "coverage": round(b_cov / len(b), 4)},
        "design_weighted_coverage": round(covered / population, 4),
        "expected_with_direct_coverage": round(covered),
        "expected_confirmed": round(expected_confirmed),
        "expected_confirmed_range": [round(covered * w["low"]), round(covered * w["high"])] if w else None,
        "versus_sonar_subset": {
            "sonar_subset_precision": 0.300,
            "sonar_subset_n": 3866,
            "delta": round((len(c_conf) + len(b_conf)) / max(1, len(c_direct) + len(b_direct)) - 0.300, 4),
        },
        "note": ("The 30% sonar-subset rate is not a global rate. The random "
                 "non-sonar pool is 99.8% Tier C, while the sonar subset is mostly "
                 "Tier B. Direct NCEI coverage is the binding constraint."),
    }
    (CAND / "random_audit_combined.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
