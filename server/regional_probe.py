"""Probe the credible review pool against regional survey archives."""

from __future__ import annotations

import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .regional_archives import probe
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"


def main() -> None:
    rows = []
    seen = set()
    for name, tag in (("final_15.csv", "verified"), ("cross_grid.csv", "credible")):
        path = CAND / name
        if not path.exists():
            continue
        for r in csv.DictReader(path.open(encoding="utf-8")):
            fid = r["feature_id"]
            if fid in seen:
                continue
            seen.add(fid)
            rows.append({"feature_id": fid, "set": tag,
                         "lat": float(r["lat"]), "lng": float(r["lng"])})
    print(f"probing {len(rows)} candidates", flush=True)

    def work(row):
        try:
            res = probe(row["lat"], row["lng"])
        except Exception as exc:
            res = {"error": repr(exc)[:120]}
        out = dict(row)
        for name, r in res.items():
            if name == "error":
                out["error"] = r
                continue
            out[f"{name}_n"] = r.get("n")
            out[f"{name}_km"] = r.get("nearest_km")
            if name == "emodnet":
                out["emodnet_id"] = r.get("identifier", "")
                out["emodnet_resolution"] = r.get("resolution", "")
            elif name == "jamstec":
                out["jamstec_ships"] = ";".join(r.get("ships") or [])
            elif name == "usgs":
                out["usgs_fans"] = ";".join(str(x.get("fan") or "") for x in r.get("fans") or [])
            elif name == "niwa":
                out["niwa_surveys"] = ";".join(str(x.get("survey") or "") for x in r.get("surveys") or [])
            elif name == "gns":
                out["gns_names"] = ";".join(r.get("names") or [])
            elif name == "ga":
                out["ga_m"] = r.get("depth_m")
        hits = 0
        for name in ("emodnet", "jamstec", "usgs", "niwa"):
            if (out.get(f"{name}_n") or 0) > 0:
                hits += 1
        if out.get("ga_m") is not None:
            hits += 1
        out["archives_hit"] = hits
        out["name_context"] = int((out.get("gns_n") or 0) > 0)
        return out

    out = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i, row in enumerate(pool.map(work, rows), 1):
            out.append(row)
            if i % 20 == 0:
                print(f"  {i}/{len(rows)}", flush=True)

    fields = ["feature_id", "set", "lat", "lng", "archives_hit", "name_context",
              "emodnet_n", "emodnet_km", "emodnet_id", "emodnet_resolution",
              "jamstec_n", "jamstec_km", "jamstec_ships",
              "usgs_n", "usgs_km", "usgs_fans",
              "niwa_n", "niwa_km", "niwa_surveys",
              "gns_n", "gns_km", "gns_names",
              "ga_m", "error"]
    with open(CAND / "regional_coverage.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    summary = {
        "candidates": len(out),
        "verified": sum(1 for r in out if r["set"] == "verified"),
        "credible": sum(1 for r in out if r["set"] == "credible"),
        "hits": {name: sum(1 for r in out if (r.get(f"{name}_n") or 0) > 0)
                 for name in ("emodnet", "jamstec", "usgs", "niwa")},
        "ga_depth": sum(1 for r in out if r.get("ga_m") is not None),
        "name_context": sum(1 for r in out if (r.get("gns_n") or 0) > 0),
        "any_sonar_archive": sum(1 for r in out if (r.get("archives_hit") or 0) > 0),
        "any_archive_or_name": sum(1 for r in out if (r.get("archives_hit") or 0) > 0 or (r.get("gns_n") or 0) > 0),
    }
    (CAND / "regional_coverage_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
