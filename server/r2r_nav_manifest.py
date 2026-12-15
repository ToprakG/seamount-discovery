"""Build the R2R navigation manifest for the targeted-pull queue.

For every targeted survey, check whether R2R exposes a processed navigation
product (`r2rnav_geocsv`) and record its fileset id, size, and download URL.
This is the index needed for per-file position lookup.
"""

from __future__ import annotations

import csv
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
QUEUE = CAND / "raw_queue_v2.csv"
OUT = CAND / "targeted_nav_manifest.csv"
SUMMARY = CAND / "targeted_nav_manifest.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.7)"}


def cruise_id(url: str, fallback: str) -> str:
    m = re.search(r"/([A-Za-z0-9_-]+)_mb\.html", url or "")
    return m.group(1) if m else fallback


def nav_info(cruise: str) -> dict:
    try:
        html = urllib.request.urlopen(
            urllib.request.Request(f"https://www.rvdata.us/search/cruise/{cruise}", headers=UA),
            timeout=25,
        ).read().decode("utf-8", "ignore")
    except Exception as exc:
        return {"cruise": cruise, "has_nav": False, "error": repr(exc)[:80]}
    if "r2rnav_geocsv" not in html:
        return {"cruise": cruise, "has_nav": False}
    m = re.search(r"r2rnav_geocsv.*?/product-list/(\d+).*?Download Data \(([^)]+)\)", html, re.S)
    fileset = m.group(1) if m else ""
    size = m.group(2).strip() if m else ""
    return {
        "cruise": cruise,
        "has_nav": bool(fileset),
        "fileset": fileset,
        "size": size,
        "nav_url": f"https://service.rvdata.us/data/cruise/{cruise}/fileset/{fileset}" if fileset else "",
        "ncei_url": f"https://www.ncei.noaa.gov/archive/accession/0181416/data/0-data/{cruise}_{fileset}_r2rnav/" if fileset else "",
    }


def main() -> None:
    queue = [r for r in csv.DictReader(QUEUE.open()) if r["action"] == "targeted_pull"]
    cruises = {}
    for r in queue:
        cruises.setdefault(cruise_id(r.get("download_url", ""), r.get("survey_id", "")), []).append(r["feature_id"])
    info = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for fut in as_completed([pool.submit(nav_info, c) for c in cruises]):
            d = fut.result()
            info[d["cruise"]] = d
    rows = []
    for r in queue:
        c = cruise_id(r.get("download_url", ""), r.get("survey_id", ""))
        d = info.get(c, {})
        rows.append({
            "feature_id": r["feature_id"], "survey": r.get("survey_id"), "cruise": c,
            "priority": r.get("priority"), "has_nav": d.get("has_nav", False),
            "nav_fileset": d.get("fileset", ""), "nav_size": d.get("size", ""),
            "nav_url": d.get("nav_url", ""), "ncei_url": d.get("ncei_url", ""),
        })
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    covered = sum(1 for r in rows if r["has_nav"])
    summary = {
        "targeted_rows": len(rows),
        "unique_cruises": len(cruises),
        "cruises_with_nav": sum(1 for d in info.values() if d.get("has_nav")),
        "rows_with_nav": covered,
        "rows_without_nav": len(rows) - covered,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
