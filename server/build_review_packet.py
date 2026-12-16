"""Build the review packet from the five evidence sources.

Outputs a uniform CSV, a summary JSON, and a manifest with SHA-256 for every
input. One command rebuilds the packet.

Sources:
  * final_15.csv + final_review.csv          (finalists)
  * audit_survivors.csv                      (random-audit survivors)
  * mb_batch_results.csv + mb_batch_context  (MB-System)
  * review_additions_2026-12-10.csv          (new MB-System clean candidate)
  * regional_measurements_ga_niwa.csv        (GA/NIWA)
  * regional_measurements.csv                (EMODnet)
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from .rescore_offset import limit_kernel, score

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT_CSV = CAND / "review_packet.csv"
OUT_JSON = CAND / "review_packet.json"
MANIFEST = CAND / "review_packet_manifest.json"

DEG_KM = 111.0
INPUTS = [
    "review_set_35.csv",
    "final_15.csv",
    "final_review.csv",
    "finalist_patch_fill.csv",
    "audit_survivors.csv",
    "mb_batch_results.csv",
    "mb_batch_context.csv",
    "review_additions_2026-12-10.csv",
    "regional_measurements_ga_niwa.csv",
    "regional_measurements.csv",
    "global_geophysics.csv",
    "mgds_measurements.csv",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_heights() -> dict[str, float]:
    heights = {}
    for name, key in [("global_geophysics.csv", "height_m"),
                      ("raw_survey_queue_b.csv", "height_m")]:
        p = CAND / name
        if not p.exists():
            continue
        for r in csv.DictReader(p.open()):
            try:
                heights[r["feature_id"]] = float(r[key])
            except (KeyError, ValueError):
                pass
    for name in ("crossmatched.jsonl", "sonar_confirmed.jsonl"):
        p = CAND / name
        if not p.exists():
            continue
        for line in p.open():
            try:
                r = json.loads(line)
                heights.setdefault(r["feature_id"], float(r.get("height") or 0))
            except Exception:
                continue
    return heights


def main() -> None:
    heights = load_heights()
    positions = {}
    context = {}
    for name in ("final_15.csv", "audit_survivors.csv", "raw_survey_queue_b.csv",
                 "regional_measurements_ga_niwa.csv", "regional_measurements.csv",
                 "review_additions_2026-12-10.csv"):
        p = CAND / name
        if not p.exists():
            continue
        for r in csv.DictReader(p.open()):
            try:
                positions.setdefault(r["feature_id"], (float(r["lat"]), float(r["lng"])))
            except (KeyError, ValueError):
                pass
    for name in ("audit_context.csv", "final_context.csv",
                 "regional_measurements_ga_niwa_context.csv"):
        p = CAND / name
        if not p.exists():
            continue
        for r in csv.DictReader(p.open()):
            context.setdefault(r["feature_id"], {}).update(
                {k: v for k, v in r.items() if k in
                 ("sudst_km", "catalog_km", "sed_m", "plate_km", "gebco_km")}
            )
    measurements: dict[str, dict] = {}

    # Finalists
    final_ids = {r["feature_id"] for r in csv.DictReader((CAND / "final_15.csv").open())}
    for r in csv.DictReader((CAND / "final_review.csv").open()):
        if r["feature_id"] not in final_ids:
            continue
        off = float(r["sonar_offset_deg"]) if r.get("sonar_offset_deg") else None
        measurements[r["feature_id"]] = {
            "source": "finalist", "provider": r.get("sonar_provider") or "multibeam",
            "height": float(r.get("height_m") or heights.get(r["feature_id"]) or 0),
            "relief": float(r["sonar_relief_m"]) if r.get("sonar_relief_m") else None,
            "offset": (off * DEG_KM) if off is not None and off <= 1.0 else None,
            "valid": float(r["sonar_valid"]) if r.get("sonar_valid") else None,
            "evidence": "direct multibeam",
        }

    # Direct patches for finalists missing an offset in final_review
    p = CAND / "finalist_patch_fill.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "source": "finalist", "provider": "NCEI multibeam",
                "height": float(r["height_m"]),
                "relief": float(r["relief_m"]),
                "offset": float(r["peak_offset_deg"]) * DEG_KM,
                "valid": float(r["valid_fraction"]),
                "evidence": "direct NCEI patch",
            }

    # Audit survivors
    for r in csv.DictReader((CAND / "audit_survivors.csv").open()):
        measurements[r["feature_id"]] = {
            "source": "audit", "provider": "NCEI multibeam",
            "height": float(heights.get(r["feature_id"]) or 0),
            "relief": float(r["relief_m"]) if r.get("relief_m") else None,
            "offset": (float(r["peak_offset_deg"]) * DEG_KM
                       if r.get("peak_offset_deg") else None),
            "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
            "evidence": "random-audit patch",
        }

    # MB-System results + context
    ctx = {}
    p = CAND / "mb_batch_context.csv"
    if p.exists():
        ctx = {r["feature_id"]: r for r in csv.DictReader(p.open())}
    q = {}
    p = CAND / "raw_survey_queue_b.csv"
    if p.exists():
        q = {r["feature_id"]: r for r in csv.DictReader(p.open())}
    for r in csv.DictReader((CAND / "mb_batch_results.csv").open()):
        if r.get("status") != "sonar_confirmed":
            continue
        fid = r["feature_id"]
        measurements[fid] = {
            "source": "mb_system", "provider": "MB-System",
            "height": float((q.get(fid) or {}).get("height_m") or heights.get(fid) or 0),
            "relief": float(r["relief_m"]) if r.get("relief_m") else None,
            "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
            "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
            "evidence": "raw multibeam",
            "context": ctx.get(fid, {}),
        }

    # Additions
    p = CAND / "review_additions_2026-12-10.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            fid = r["feature_id"]
            measurements[fid] = {
                "source": "mb_system", "provider": "MB-System",
                "height": float(heights.get(fid) or 0),
                "relief": float(r["relief_m"]), "offset": float(r["offset_km"]),
                "valid": 0.5, "evidence": "raw multibeam",
                "context": {"sed_m": r.get("sediment_m"), "plate_km": r.get("plate_km"),
                            "sudst_km": r.get("catalog_gap_km"), "clean": "True"},
            }

    # GA / NIWA
    p = CAND / "regional_measurements_ga_niwa.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "source": "ga_niwa", "provider": "GA/NIWA",
                "height": float(r.get("height_m") or 0),
                "relief": float(r["relief_m"]) if r.get("relief_m") else None,
                "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
                "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
                "evidence": "regional grid",
            }

    # EMODnet
    p = CAND / "regional_measurements.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            measurements[r["feature_id"]] = {
                "source": "emodnet", "provider": "EMODnet",
                "height": float(r.get("height_m") or 0),
                "relief": float(r["relief_m"]) if r.get("relief_m") else None,
                "offset": float(r["peak_offset_km"]) if r.get("peak_offset_km") else None,
                "valid": float(r["valid_fraction"]) if r.get("valid_fraction") else None,
                "evidence": "regional grid",
            }

    mgds = {}
    p = CAND / "mgds_measurements.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            mgds[r["feature_id"]] = r

    # Packet rows: frozen 35 + additions
    ids = [r["feature_id"] for r in csv.DictReader((CAND / "review_set_35.csv").open())]
    p = CAND / "review_additions_2026-12-10.csv"
    if p.exists():
        ids += [r["feature_id"] for r in csv.DictReader(p.open())]
    ids = list(dict.fromkeys(ids))

    rows = []
    for fid in ids:
        m = measurements.get(fid)
        base = {"feature_id": fid}
        g = mgds.get(fid) or {}
        mgds_fields = {
            "mgds_status": g.get("status", ""),
            "mgds_survey": g.get("entry", ""),
            "mgds_relief_m": g.get("relief_m"),
            "mgds_offset_km": g.get("offset_km"),
            "independent": g.get("status") == "sonar_confirmed",
            "mgds_flag": (
                "replicated" if g.get("status") == "sonar_confirmed" else
                "conflict" if g.get("status") == "rejected_shape" else
                "no_data" if g.get("status") == "no_data" else "untested"
            ),
        }
        if not m or m.get("relief") is None or m.get("offset") is None or not m.get("height"):
            rows.append({**base, **mgds_fields, "source": (m or {}).get("source", ""),
                         "provider": (m or {}).get("provider", ""),
                         "status": "insufficient", "reason": "no joined measurement"})
            continue
        literal, kernel, reason = score(m["relief"], m["offset"], m.get("valid"), m["height"])
        c = {**context.get(fid, {}), **(m.get("context") or {})}
        lat, lng = positions.get(fid, (None, None))
        rows.append({
            **base,
            **mgds_fields,
            "source": m["source"], "provider": m["provider"],
            "lat": lat, "lng": lng,
            "height_m": round(m["height"], 1),
            "relief_m": round(m["relief"], 1),
            "offset_km": round(m["offset"], 1),
            "limit_km": round(limit_kernel(m["height"]), 1),
            "valid_fraction": m.get("valid"),
            "catalog_gap_km": c.get("sudst_km") or c.get("catalog_gap_km") or c.get("catalog_km"),
            "sediment_m": c.get("sed_m"),
            "plate_km": c.get("plate_km"),
            "evidence": m.get("evidence", ""),
            "status": "pass" if kernel else "reject",
            "literal_status": "pass" if literal else "reject",
            "reason": reason,
        })

    fields = ["feature_id", "source", "provider", "lat", "lng", "height_m", "relief_m",
              "offset_km", "limit_km", "valid_fraction", "catalog_gap_km", "sediment_m",
              "plate_km", "evidence", "status", "literal_status", "reason",
              "mgds_status", "mgds_survey", "mgds_relief_m", "mgds_offset_km", "independent",
              "mgds_flag"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    summary = {
        "rows": len(rows),
        "status": dict(Counter(r["status"] for r in rows)),
        "independent": sum(1 for r in rows if r.get("independent")),
        "by_mgds_flag": dict(Counter(r.get("mgds_flag", "") for r in rows)),
        "by_source": {
            src: dict(Counter(r["status"] for r in rows if r["source"] == src))
            for src in sorted({r["source"] for r in rows})
        },
        "rule": "offset_km <= max(2.0, 1.5*2.4*H_km) + 2.6",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "generated_by": "server/build_review_packet.py",
        "inputs": [],
    }
    for name in INPUTS:
        p = CAND / name
        if p.exists():
            manifest["inputs"].append({
                "file": name,
                "bytes": p.stat().st_size,
                "sha256": sha256(p),
            })
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"wrote {OUT_CSV}, {OUT_JSON}, {MANIFEST}")


if __name__ == "__main__":
    main()
