"""Cross-match the reconciled candidates against the full seamount catalogs.

Sources:
* SDUST2026SM + SIO2023 combined census (69,770 entries, GitHub mirror of the
  Zenodo/ESSD dataset), with GEBCO_2026 summit depth and TID.
* SIO/KW legacy catalog (already used by the live scanner).
* GEBCO undersea feature names (for display).

Output reclassifies every feature into:
  catalog_known_sonar      matched, summit cell directly measured (TID 10-17)
  catalog_known_predicted  matched, summit cell predicted (TID 40/unknown)
  sonar_only               no catalog match, but public multibeam coverage
  gravity_only             no catalog match and no sonar -> not a discovery
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from seamount_pipeline.dedup import CatalogIndex

from .catalog import SioCatalog
from .state import DATA_DIR

CATALOG_DIR = DATA_DIR / "catalogs"
OUT = DATA_DIR / "candidates"


def load_sdust():
    data = json.loads((CATALOG_DIR / "sdust_seamounts.json").read_text(encoding="utf-8"))
    lon = data["lon"]
    lat = data["lat"]
    height = data["height_m"]
    tid = data["tid"]
    name = data["name"]
    cat = data["cat"]
    index = CatalogIndex(lon, lat)
    return index, {"lon": lon, "lat": lat, "height": height, "tid": tid, "name": name, "cat": cat}


def classify(rec: dict, idx, tab) -> dict:
    lat, lng = float(rec["lat"]), float(rec["lng"])
    nearest = idx.nearest(lng, lat)
    d = float(nearest.distance_km)
    i = nearest.index
    h = float(tab["height"][i] or 0.0)
    cand_h = float(rec.get("height") or 0.0)
    ratio = cand_h / h if h else None
    v = rec.get("verification") or {}
    sonar = v.get("sonar_coverage_fraction") or 0.0
    direct = v.get("tid_direct_fraction") or 0.0
    match = {
        "distance_km": round(d, 2),
        "height_m": h,
        "height_ratio": None if ratio is None else round(ratio, 2),
        "tid": tab["tid"][i],
        "name": tab["name"][i] or "",
        "catalog_id": tab["cat"][i] or "",
    }
    if d <= 10.0:
        tid = tab["tid"][i]
        new_status = "catalog_known_sonar" if isinstance(tid, int) and 10 <= tid <= 17 else "catalog_known_predicted"
    elif sonar >= 0.05:
        new_status = "sonar_only"
    elif direct >= 0.05:
        new_status = "direct_tid_only"
    else:
        new_status = "gravity_only"
    out = dict(rec)
    out["sdust_match"] = match
    out["new_status"] = new_status
    return out


def main() -> None:
    idx, tab = load_sdust()
    sio = SioCatalog()
    rows = []
    with (OUT / "reconciled.jsonl").open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    counts = Counter()
    out_rows = []
    examples = []
    for r in rows:
        rec = classify(r, idx, tab)
        # Legacy catalog identity is a second opinion.
        try:
            m = sio.match(float(r["lng"]), float(r["lat"]), float(r.get("height") or 0.0), 6.0)
        except Exception:
            m = None
        if m is not None and rec["new_status"].startswith("gravity"):
            rec["new_status"] = "catalog_known_predicted"
            rec["sio_match"] = {"name": m.name, "distance_km": m.distance_km, "height_m": m.height_m}
        counts[rec["new_status"]] += 1
        out_rows.append(rec)
        if rec["new_status"] == "sonar_only" and len(examples) < 10:
            examples.append(rec)

    with (OUT / "crossmatched.jsonl").open("w", encoding="utf-8") as fh:
        for r in out_rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")

    summary = {
        "total": len(out_rows),
        "by_status": dict(counts),
        "match_10km": sum(1 for r in out_rows if (r.get("sdust_match") or {}).get("distance_km", 999) <= 10),
        "match_20km": sum(1 for r in out_rows if (r.get("sdust_match") or {}).get("distance_km", 999) <= 20),
        "sonar_only_examples": [
            {"feature_id": r.get("feature_id"), "lat": r.get("lat"), "lng": r.get("lng"),
             "height": r.get("height"), "sonar": (r.get("verification") or {}).get("sonar_coverage_fraction")}
            for r in examples
        ],
        "output": str(OUT / "crossmatched.jsonl"),
    }
    (DATA_DIR / "research" / "crossmatch_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
