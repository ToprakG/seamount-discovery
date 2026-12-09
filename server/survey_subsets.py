"""Measure individual NCEI multibeam surveys without processing raw files.

The main NCEI mosaic omits many surveys, but the ``multibeam_mosaic_subsets``
ImageServer can render a single ``SURVEY_ID`` for a bbox.  That is the shortcut
around MB-System: for each Tier-1 target with a raw survey, request its survey
subset and measure the edifice.

    PYTHONPATH=src .venv/bin/python -m server.survey_subsets
"""

from __future__ import annotations

import io
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import tifffile

from .sonar_confirm import _decide, measure
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
SUBSETS = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_mosaics/multibeam_mosaic_subsets/ImageServer/exportImage"


def subset_patch(lat: float, lng: float, survey_id: int, half: float = 0.2,
                 size: int = 300):
    rule = json.dumps({"where": f"SURVEY_ID={int(survey_id)}"})
    p = {
        "bbox": f"{lng - half},{lat - half},{lng + half},{lat + half}",
        "bboxSR": "4326", "imageSR": "4326", "size": f"{size},{size}",
        "format": "tiff", "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation",
        "mosaicRule": rule, "f": "image",
    }
    u = SUBSETS + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.2)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return tifffile.imread(io.BytesIO(r.read()))


def check(rec: dict) -> dict:
    lat, lng = float(rec["lat"]), float(rec["lng"])
    out = {
        "feature_id": rec.get("feature_id"), "lat": lat, "lng": lng,
        "height_m": float(rec.get("height") or 0),
        "catalog_km": (rec.get("sdust_match") or {}).get("distance_km"),
        "surveys": [],
        "status": "no_survey",
    }
    best = None
    for s in rec.get("ncei_surveys") or []:
        sid = s.get("survey_id")
        if sid is None:
            continue
        try:
            arr = subset_patch(lat, lng, int(sid))
            m = measure(arr, lat, lng, 0.2)
            row = {"survey_id": sid, "platform": s.get("platform"), **m}
            if m.get("ok"):
                row["relief_ratio"] = round(float(m.get("relief_m") or 0) / max(out["height_m"], 1), 2)
                row["status"] = "sonar_confirmed" if (
                    (m.get("relief_m") or 0) >= 300
                    and 0.4 <= row["relief_ratio"] <= 4.0
                    and (m.get("peak_offset_deg") or 9) <= 0.1
                    and (m.get("valid_fraction") or 0) >= 0.08
                ) else "rejected_shape"
            else:
                row["status"] = "no_coverage"
            out["surveys"].append(row)
            if row.get("status") == "sonar_confirmed" and (
                best is None or row["valid_fraction"] > best["valid_fraction"]
            ):
                best = row
        except Exception as exc:
            out["surveys"].append({"survey_id": sid, "status": "error", "error": repr(exc)[:100]})
    if best:
        out.update(best)
        out["status"] = "sonar_confirmed"
        out["provider"] = "ncei_survey_subset"
    elif any(s.get("status") == "rejected_shape" for s in out["surveys"]):
        out["status"] = "rejected_shape"
    elif any(s.get("status") == "no_coverage" for s in out["surveys"]):
        out["status"] = "no_coverage"
    return out


def main() -> None:
    rows = []
    with open(CAND / "raw_archive_targets.jsonl", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("ncei_surveys"):
                rows.append(r)
    print(f"{len(rows)} targets with raw surveys", flush=True)
    out = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, res in enumerate(pool.map(check, rows), 1):
            out.append(res)
            print(f"  {i}/{len(rows)} {res['feature_id']} {res['status']}", flush=True)
    with open(CAND / "raw_archive_measured.jsonl", "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    from collections import Counter
    counts = Counter(r["status"] for r in out)
    confirmed = [r for r in out if r["status"] == "sonar_confirmed"]
    summary = {
        "targets_with_surveys": len(rows),
        "status": dict(counts),
        "confirmed": len(confirmed),
        "confirmed_rows": confirmed,
        "out": str(CAND / "raw_archive_measured.jsonl"),
    }
    (DATA_DIR / "research" / "raw_archive_measured.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
