"""MGDS adapter: per-file multibeam coverage from the MGDS FileServer.

MGDS (Marine Geoscience Data System) exposes a FileServer REST endpoint that
returns individual data files with their start/stop coordinates and timestamps.
Filtering by `file_format=MBSystem` gives actual multibeam files, not cruise
tracklines.

For each candidate, query a +/-0.35 degree box, keep MBSystem files, compute
the distance from the candidate to the file's start-stop segment, and write:

  data/candidates/mgds_coverage.csv   one row per candidate
  data/candidates/mgds_files.csv      one row per candidate-file match
  data/candidates/mgds_coverage.json  summary

Usage:
  PYTHONPATH=src .venv/bin/python -m server.mgds_adapter \
      --input data/candidates/review_packet.csv --status pass
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
BASE = "https://www.marine-geo.org/services/FileServer"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.9)"}


def hav(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def segment_km(lat: float, lng: float, s: tuple, e: tuple) -> float | None:
    """Distance from the candidate to the start-stop segment (local planar)."""
    if not s or not e:
        return None
    coslat = math.cos(math.radians(lat))
    x0, y0 = (s[1] - lng) * 111.0 * coslat, (s[0] - lat) * 111.0
    x1, y1 = (e[1] - lng) * 111.0 * coslat, (e[0] - lat) * 111.0
    dx, dy = x1 - x0, y1 - y0
    den = dx * dx + dy * dy
    t = 0.0 if den == 0 else max(0.0, min(1.0, -(x0 * dx + y0 * dy) / den))
    px, py = x0 + t * dx, y0 + t * dy
    return round(math.hypot(px, py), 1)


def _attr(el, name):
    return el.attrib.get(name) if el is not None else None


def query(lat: float, lng: float, half: float = 0.35) -> list[dict]:
    p = {
        "minlongitude": round(lng - half, 4), "maxlongitude": round(lng + half, 4),
        "minlatitude": round(lat - half, 4), "maxlatitude": round(lat + half, 4),
        "file_format": "MBSystem", "format": "full_info",
    }
    url = BASE + "?" + urllib.parse.urlencode(p)
    try:
        raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for f in root.iter():
        if not f.tag.endswith("}file"):
            continue
        name = next((c.text for c in f.iter() if c.tag.endswith("}file_name")), "")
        start = next((c.attrib for c in f.iter() if c.tag.endswith("}start")), {})
        stop = next((c.attrib for c in f.iter() if c.tag.endswith("}stop")), {})
        details = next((c.text for c in f.iter() if c.tag.endswith("}details")), "")
        s = (float(start["lat"]), float(start["lon"])) if "lat" in start and "lon" in start else None
        e = (float(stop["lat"]), float(stop["lon"])) if "lat" in stop and "lon" in stop else None
        d = segment_km(lat, lng, s, e) if s and e else None
        if d is None and s:
            d = round(hav(lat, lng, s[0], s[1]), 1)
        out.append({
            "data_uid": f.attrib.get("data_uid", ""),
            "data_set_uid": f.attrib.get("data_set_uid", ""),
            "entry_id": f.attrib.get("entry_id", ""),
            "file_name": name, "start": start, "stop": stop,
            "distance_km": d, "details": (details or "")[:80],
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(CAND / "review_packet.csv"))
    ap.add_argument("--status", default="pass")
    ap.add_argument("--filter-col", default="")
    ap.add_argument("--filter-val", default="")
    ap.add_argument("--out-prefix", default="mgds_coverage")
    ap.add_argument("--half", type=float, default=0.35)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    rows = []
    for r in csv.DictReader(Path(args.input).open()):
        if args.status and "status" in r and r.get("status") != args.status:
            continue
        if args.filter_col and r.get(args.filter_col) != args.filter_val:
            continue
        if not r.get("lat") or not r.get("lng"):
            continue
        rows.append(r)
    print(f"{len(rows)} candidates", flush=True)

    cov, files = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(query, float(r["lat"]), float(r["lng"]), args.half): r for r in rows}
        for fut in as_completed(futures):
            r = futures[fut]
            hits = fut.result()
            hits.sort(key=lambda h: (h["distance_km"] if h["distance_km"] is not None else 9e9))
            best = hits[0] if hits else None
            cov.append({
                "feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
                "MGDS_files": len(hits),
                "nearest_km": best["distance_km"] if best else None,
                "nearest_entry": best["entry_id"] if best else "",
                "nearest_file": best["file_name"] if best else "",
                "nearest_uid": best["data_uid"] if best else "",
                "nearest_date": (best["start"].get("date", "") if best else ""),
            })
            for h in hits[:25]:
                files.append({
                    "feature_id": r["feature_id"], "entry_id": h["entry_id"],
                    "data_uid": h["data_uid"], "file_name": h["file_name"],
                    "distance_km": h["distance_km"],
                    "start_lat": h["start"].get("lat", ""), "start_lon": h["start"].get("lon", ""),
                    "start_date": h["start"].get("date", ""),
                    "stop_lat": h["stop"].get("lat", ""), "stop_lon": h["stop"].get("lon", ""),
                })
            print(f"  {r['feature_id']} hits={len(hits)} nearest={best['distance_km'] if best else None}", flush=True)

    cov.sort(key=lambda c: (c["nearest_km"] is None, c["nearest_km"] or 9e9))
    with (CAND / f"{args.out_prefix}.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(cov[0]) if cov else [])
        w.writeheader(); w.writerows(cov)
    with (CAND / f"{args.out_prefix}_files.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(files[0]) if files else [])
        w.writeheader(); w.writerows(files)

    summary = {
        "candidates": len(cov),
        "with_mgds": sum(1 for c in cov if c["MGDS_files"] > 0),
        "within_20km": sum(1 for c in cov if c["nearest_km"] is not None and c["nearest_km"] <= 20),
        "within_50km": sum(1 for c in cov if c["nearest_km"] is not None and c["nearest_km"] <= 50),
        "hits": [
            {"feature_id": c["feature_id"], "nearest_km": c["nearest_km"],
             "entry": c["nearest_entry"], "file": c["nearest_file"]}
            for c in cov if c["MGDS_files"] > 0
        ],
    }
    (CAND / f"{args.out_prefix}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "hits"}, indent=2))


if __name__ == "__main__":
    main()
