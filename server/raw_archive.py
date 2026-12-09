"""Mine raw multibeam archives and crowdsourced sonar for the Tier-1 targets.

This does not pretend to grid raw MB-System files.  It answers the prior
question: does a survey exist at the target, what is its download URL, and are
there processed/XYZ/GSF files or only raw MB57 pings?  Targets with only raw
pings are queued for MB-System processing; targets with no survey at all need a
new survey or a regional archive.

Sources:
* NCEI MBBDB tracklines (``multibeam_datasets`` layer 2) with DOWNLOAD_URL.
* NCEI survey landing pages (file inventory).
* IHO CSB pointstore count (preview endpoint; frequently empty).
"""

from __future__ import annotations

import csv
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
TRACK = "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_datasets/MapServer/2/query"
CSB = "https://q81rej0j12.execute-api.us-east-1.amazonaws.com/count"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.2)"}


def _json(url: str, timeout: float = 25.0):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def _text(url: str, timeout: float = 30.0) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def ncei_surveys(lat: float, lng: float, pad: float = 0.3) -> list[dict]:
    p = {
        "where": "1=1",
        "geometry": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}",
        "geometryType": "esriGeometryEnvelope", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "SURVEY_ID,SURVEY_NAME,DATASET_NAME,PLATFORM,DOWNLOAD_URL,FILE_COUNT,DATA_TYPE,START_DATE,END_DATE",
        "returnGeometry": "false", "resultRecordCount": "25", "f": "json",
    }
    try:
        d = _json(TRACK + "?" + urllib.parse.urlencode(p))
        return [f.get("attributes", {}) for f in d.get("features", [])]
    except Exception:
        return []


def csb_count(lat: float, lng: float, pad: float = 0.2) -> int | None:
    p = {"bbox": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}"}
    try:
        d = _json(CSB + "?" + urllib.parse.urlencode(p), timeout=20)
        return int(d.get("count", 0))
    except Exception:
        return None


def file_inventory(url: str) -> dict:
    try:
        body = _text(url)
    except Exception:
        return {}
    links = re.findall(r'href="([^"]+)"', body)
    links = [html.unescape(x) for x in links]
    out = {"mb": 0, "gsf": 0, "xyz": 0, "nc": 0, "grid": 0}
    for link in links:
        low = link.lower()
        if ".mb" in low:
            out["mb"] += 1
        elif low.endswith(".gsf") or ".gsf." in low:
            out["gsf"] += 1
        elif low.endswith(".xyz") or ".xyz." in low:
            out["xyz"] += 1
        elif low.endswith(".nc") or ".nc." in low:
            out["nc"] += 1
        elif "grid" in low:
            out["grid"] += 1
    return out


def main() -> None:
    targets = list(csv.DictReader(open(CAND / "gravity_only_targets.csv", encoding="utf-8")))
    print(f"{len(targets)} targets", flush=True)
    rows = []
    for i, t in enumerate(targets, 1):
        lat, lng = float(t["lat"]), float(t["lng"])
        surveys = ncei_surveys(lat, lng)
        csb = csb_count(lat, lng)
        inv = []
        for s in surveys[:4]:
            url = s.get("DOWNLOAD_URL") or ""
            files = file_inventory(url) if url else {}
            inv.append({
                "survey_id": s.get("SURVEY_ID"),
                "platform": s.get("PLATFORM"),
                "file_count": s.get("FILE_COUNT"),
                "url": url,
                "files": files,
            })
        raw_only = bool(inv) and all(v["files"].get("mb", 0) and not any(v["files"].get(k, 0) for k in ("gsf", "xyz", "nc", "grid")) for v in inv)
        row = {
            **t,
            "ncei_surveys": inv,
            "csb_soundings": csb,
            "raw_only": raw_only,
        }
        rows.append(row)
        print(f"  {i}/{len(targets)} {t['feature_id']} surveys={len(inv)} csb={csb} raw_only={raw_only}", flush=True)
        time.sleep(0.2)

    out = CAND / "raw_archive_targets.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")

    summary = {
        "targets": len(rows),
        "with_ncei_survey": sum(1 for r in rows if r["ncei_surveys"]),
        "with_processed": sum(1 for r in rows if any(
            v["files"].get(k) for v in r["ncei_surveys"] for k in ("gsf", "xyz", "nc", "grid"))),
        "raw_only": sum(1 for r in rows if r["raw_only"]),
        "with_csb": sum(1 for r in rows if (r["csb_soundings"] or 0) > 0),
        "out": str(out),
    }
    (DATA_DIR / "research" / "raw_archive_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
