"""Re-score sonar confirmations with a radius-aware peak-offset rule.

Legacy rule: peak offset <= 0.08 deg (8.9 km), fixed.
New rule:    peak offset <= max(2 km, 1.5 * 2.4 * H_km).

The new limit follows the gravity anomaly of a Gaussian edifice: the VGG peak
sits near sqrt(2)*sigma, and sigma = 2.4*H. For H=500 m this is ~1.7 km, so the
2 km floor is generous; for H=2,000 m it is 7.2 km.

Inputs: sonar_confirm results, audit survivors, MB-System batch, review set.
Output: data/candidates/rescore_offset.csv + summary JSON.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT = CAND / "rescore_offset.csv"
SUMMARY = CAND / "rescore_offset_summary.json"

DEG_KM = 111.0


def limit_literal(height_m: float) -> float:
    return max(2.0, 1.5 * 2.4 * (height_m / 1000.0))


def limit_kernel(height_m: float, kernel_km: float = 2.6) -> float:
    """Literal rule plus one detection-kernel of positional slack.

    The VGG grid is smoothed with sigma = 1.4 arcmin = 2.6 km. A peak cannot be
    located better than that kernel, so the literal geometric limit alone
    rejects real edifices whose gravity and sonar peaks differ by ~3-5 km.
    """
    return max(2.0, 1.5 * 2.4 * (height_m / 1000.0)) + kernel_km


def score(relief, offset_km, valid, height):
    if relief is None or offset_km is None or height is None:
        return None, None, "insufficient_data"
    reasons = []
    if relief < 300.0:
        reasons.append("relief < 300 m")
    ratio = relief / height if height else 0.0
    if not (0.4 <= ratio <= 4.0):
        reasons.append("relief/height outside 0.4-4")
    if valid is None or valid < 0.2:
        reasons.append("valid fraction < 0.2")
    base = not reasons
    literal = base and offset_km <= limit_literal(height)
    kernel = base and offset_km <= limit_kernel(height)
    if base and not literal:
        if kernel:
            reasons.append(
                f"offset {offset_km:.1f} > literal {limit_literal(height):.1f} km; "
                f"inside kernel {limit_kernel(height):.1f} km"
            )
        else:
            reasons.append(
                f"offset {offset_km:.1f} > kernel {limit_kernel(height):.1f} km"
            )
    return literal, kernel, "; ".join(reasons)


def load_heights() -> dict[str, float]:
    heights = {}
    for p, key in [
        (CAND / "global_geophysics_ocean.csv", "height_m"),
        (CAND / "raw_survey_queue_b.csv", "height_m"),
    ]:
        if p.exists():
            for r in csv.DictReader(p.open()):
                try:
                    heights[r["feature_id"]] = float(r[key])
                except (KeyError, ValueError):
                    pass
    for p in [CAND / "crossmatched.jsonl", CAND / "sonar_confirmed.jsonl",
              CAND / "random_audit_results.jsonl"]:
        if not p.exists():
            continue
        for line in p.open():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                heights.setdefault(r["feature_id"], float(r.get("height") or 0))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
    return heights


def main() -> None:
    heights = load_heights()
    rows = []

    # 1. sonar_confirm results
    p = CAND / "sonar_confirmed.jsonl"
    if p.exists():
        for line in p.open():
            if not line.strip():
                continue
            r = json.loads(line)
            m = r.get("sonar_check") or {}
            if m.get("sonar_status") != "sonar_confirmed":
                continue
            height = float(r.get("height") or heights.get(r["feature_id"]) or 0)
            offset_km = (float(m["peak_offset_deg"]) * DEG_KM
                         if m.get("peak_offset_deg") is not None else None)
            ok, ker, reason = score(float(m.get("relief_m") or 0), offset_km,
                                    m.get("valid_fraction"), height)
            rows.append({
                "source": "sonar_confirm",
                "feature_id": r["feature_id"],
                "provider": m.get("provider", ""),
                "height_m": round(height, 1),
                "relief_m": m.get("relief_m"),
                "offset_km": None if offset_km is None else round(offset_km, 1),
                "limit_km": round(limit_kernel(height), 1),
                "valid_fraction": m.get("valid_fraction"),
                "old_status": "sonar_confirmed",
                "literal_status": "pass" if ok else "reject",
                "kernel_status": "pass" if ker else "reject",
                "new_status": "pass" if ker else "reject",
                "reason": reason,
            })

    # 2. audit survivors
    p = CAND / "audit_survivors.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            height = float(heights.get(r["feature_id"]) or 0)
            offset_km = (float(r["peak_offset_deg"]) * DEG_KM
                         if r.get("peak_offset_deg") else None)
            ok, ker, reason = score(float(r.get("relief_m") or 0), offset_km,
                                    float(r.get("valid_fraction") or 0), height)
            rows.append({
                "source": "audit_survivor",
                "feature_id": r["feature_id"],
                "provider": "ncei",
                "height_m": round(height, 1),
                "relief_m": r.get("relief_m"),
                "offset_km": None if offset_km is None else round(offset_km, 1),
                "limit_km": round(limit_kernel(height), 1),
                "valid_fraction": r.get("valid_fraction"),
                "old_status": "sonar_confirmed",
                "literal_status": "pass" if ok else "reject",
                "kernel_status": "pass" if ker else "reject",
                "new_status": "pass" if ker else "reject",
                "reason": reason,
            })

    # 3. MB-System batch
    heights_b = {}
    q = CAND / "raw_survey_queue_b.csv"
    if q.exists():
        for r in csv.DictReader(q.open()):
            try:
                heights_b[r["feature_id"]] = float(r["height_m"])
            except (KeyError, ValueError):
                pass
    p = CAND / "mb_batch_results.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if r.get("status") != "sonar_confirmed":
                continue
            height = float(heights_b.get(r["feature_id"]) or 0)
            offset_km = float(r["peak_offset_km"]) if r.get("peak_offset_km") else None
            ok, ker, reason = score(float(r.get("relief_m") or 0), offset_km,
                                    float(r.get("valid_fraction") or 0), height)
            rows.append({
                "source": "mb_system",
                "feature_id": r["feature_id"],
                "provider": "mb_system",
                "height_m": round(height, 1),
                "relief_m": r.get("relief_m"),
                "offset_km": None if offset_km is None else round(offset_km, 1),
                "limit_km": round(limit_kernel(height), 1),
                "valid_fraction": r.get("valid_fraction"),
                "old_status": "sonar_confirmed",
                "literal_status": "pass" if ok else "reject",
                "kernel_status": "pass" if ker else "reject",
                "new_status": "pass" if ker else "reject",
                "reason": reason,
            })

    # 4. review set (only rows with a measurement)
    p = CAND / "review_set_35.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            if not r.get("relief_m") or not r.get("offset_km"):
                continue
            height = float(heights.get(r["feature_id"]) or 0)
            ok, ker, reason = score(float(r["relief_m"]), float(r["offset_km"]), 1.0, height)
            rows.append({
                "source": f"review:{r.get('source','')}",
                "feature_id": r["feature_id"],
                "provider": r.get("evidence", ""),
                "height_m": round(height, 1),
                "relief_m": r.get("relief_m"),
                "offset_km": r.get("offset_km"),
                "limit_km": round(limit_kernel(height), 1),
                "valid_fraction": None,
                "old_status": "review_candidate",
                "literal_status": "pass" if ok else "reject",
                "kernel_status": "pass" if ker else "reject",
                "new_status": "pass" if ker else "reject",
                "reason": reason,
            })

    fields = ["source", "feature_id", "provider", "height_m", "relief_m", "offset_km",
              "limit_km", "valid_fraction", "old_status", "literal_status",
              "kernel_status", "new_status", "reason"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    summary = {
        "rows": len(rows),
        "by_source": {},
        "by_provider": {},
    }
    for src in sorted({r["source"].split(":")[0] for r in rows}):
        sub = [r for r in rows if r["source"].split(":")[0] == src]
        summary["by_source"][src] = {
            "total": len(sub),
            "literal_pass": sum(1 for r in sub if r["literal_status"] == "pass"),
            "kernel_pass": sum(1 for r in sub if r["kernel_status"] == "pass"),
            "reject": sum(1 for r in sub if r["kernel_status"] != "pass"),
        }
    for prov in sorted({r["provider"] for r in rows}):
        sub = [r for r in rows if r["provider"] == prov]
        summary["by_provider"][prov] = {
            "total": len(sub),
            "literal_pass": sum(1 for r in sub if r["literal_status"] == "pass"),
            "kernel_pass": sum(1 for r in sub if r["kernel_status"] == "pass"),
        }
    summary["rule_literal"] = "offset_km <= max(2.0, 1.5*2.4*H_km)"
    summary["rule_kernel"] = "offset_km <= max(2.0, 1.5*2.4*H_km + 2.6)"
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
