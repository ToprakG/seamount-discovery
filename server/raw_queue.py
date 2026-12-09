"""Build a raw-survey queue for high-priority candidates without cached sonar.

For the top B/A rows that still have no sonar evidence, query NCEI MBBDB
tracklines and record the nearest track and survey download URL.  This is the
queue for MB-System processing or a targeted transit.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .state import DATA_DIR

TRACK = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_datasets/MapServer/2/query"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.4)"}
OUT = DATA_DIR / "candidates" / "raw_survey_queue.csv"


def hav(a, b, c, d):
    R = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def query(lat: float, lng: float, pad: float = 0.4, geom: bool = True):
    p = {
        "where": "1=1",
        "geometry": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}",
        "geometryType": "esriGeometryEnvelope", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "SURVEY_ID,SURVEY_NAME,PLATFORM,DOWNLOAD_URL,FILE_COUNT",
        "returnGeometry": "true" if geom else "false", "outSR": "4326",
        "resultRecordCount": "5", "geometryPrecision": "4",
        "maxAllowableOffset": "0.01", "f": "json",
    }
    u = TRACK + "?" + urllib.parse.urlencode(p)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
            d = json.loads(r.read())
    except Exception:
        return None, []
    best = 9999.0
    nearest_so_far = 9999.0
    best_attr = None
    surv = []
    for f in d.get("features", []):
        a = f.get("attributes") or {}
        dist = 9999.0
        if geom:
            for path in (f.get("geometry") or {}).get("paths", []):
                for lon, la in path:
                    dist = min(dist, hav(lat, lng, la, lon))
            best = min(best, dist)
        if a.get("SURVEY_ID") is not None:
            surv.append((dist, a))
            if dist < nearest_so_far:
                nearest_so_far = dist
                best_attr = a
    if geom:
        surv.sort(key=lambda x: x[0])
        return (best if best < 9999 else None), [a for _, a in surv]
    return None, [a for _, a in surv]


def main(limit: int = 200, source: str = "missing", workers: int = 8) -> None:
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    if source == "tierb":
        rows = con.execute(
            "SELECT * FROM candidates WHERE tier='B' ORDER BY score DESC LIMIT ?", (limit,)
        ).fetchall()
        out_path = DATA_DIR / "candidates" / "raw_survey_queue_b.csv"
    elif source == "bplus":
        b = [r for r in csv.DictReader(open(DATA_DIR / "candidates" / "tier_b_sonar.csv", encoding="utf-8"))
             if r.get("provider") == "gmrt"]
        rows = [{"feature_id": r["feature_id"], "lat": float(r["lat"]), "lng": float(r["lng"]),
                 "height": float(r["height_m"]), "tier": "B+", "score": float(r.get("score") or 0),
                 "catalog_km": float(r.get("catalog_gap_km") or 0)} for r in b[:limit]]
        out_path = DATA_DIR / "candidates" / "raw_survey_queue_bplus.csv"
    else:
        rows = con.execute(
            """SELECT c.* FROM candidates c
               WHERE c.tier IN ('A','B')
                 AND NOT EXISTS (SELECT 1 FROM evidence e WHERE e.feature_id=c.feature_id AND e.stage='sonar')
               ORDER BY c.score DESC LIMIT ?""", (limit,)
        ).fetchall()
        out_path = OUT

    cache_path = out_path.with_suffix(".jsonl")
    cache: dict[str, dict] = {}
    if cache_path.exists():
        for line in cache_path.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
                cache[r["feature_id"]] = r
            except Exception:
                continue
    todo = [r for r in rows if r["feature_id"] not in cache]
    print(f"{len(rows)} rows; {len(cache)} cached; {len(todo)} to query", flush=True)

    def work(r):
        nearest, surveys = query(r["lat"], r["lng"], geom=True)
        return {
            "feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
            "height_m": r["height"], "tier": r["tier"], "score": r["score"],
            "catalog_gap_km": None if r["catalog_km"] is None else round(float(r["catalog_km"]), 1),
            "nearest_track_km": None if nearest is None else round(nearest, 1),
            "survey_id": surveys[0].get("SURVEY_ID") if surveys else "",
            "platform": surveys[0].get("PLATFORM") if surveys else "",
            "download_url": surveys[0].get("DOWNLOAD_URL") if surveys else "",
            "file_count": surveys[0].get("FILE_COUNT") if surveys else "",
            "n_surveys": len(surveys),
        }

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(work, r): r for r in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                res = fut.result()
            except Exception as exc:
                r = futures[fut]
                res = {
                    "feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
                    "height_m": r["height"], "tier": r["tier"], "score": r["score"],
                    "catalog_gap_km": None, "nearest_track_km": None,
                    "survey_id": "", "platform": "", "download_url": "",
                    "file_count": "", "n_surveys": 0, "error": repr(exc)[:120],
                }
            cache[res["feature_id"]] = res
            with cache_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, separators=(",", ":"), default=str) + "\n")
            if i % 10 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    out = [cache[r["feature_id"]] for r in rows if r["feature_id"] in cache]
    fields = ["feature_id","lat","lng","height_m","tier","score","catalog_gap_km",
              "nearest_track_km","survey_id","platform","download_url","file_count","n_surveys"]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    close = sum(1 for x in out if x["nearest_track_km"] is not None and x["nearest_track_km"] <= 15)
    print(f"wrote {out_path} ({len(out)} rows, {close} with a track within 15 km)")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--source", choices=["missing", "bplus", "tierb"], default="missing")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    main(args.limit, args.source, args.workers)
