"""Human-label review queue and label scoring.

Exports the residual-novel province candidates (the ones that survived the
filters and verification) as a CSV for hand labelling, then scores a filled
file.  This is the P2 bridge: the 739 well-charted SYNBATH file is unavailable,
so the negative side has to be labelled by a human.

    PYTHONPATH=src .venv/bin/python -m server.labels --export
    # fill the label column (1 = seamount, 0 = false positive) and run:
    PYTHONPATH=src .venv/bin/python -m server.labels --score data/labels/review_queue.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from .experiments import BASE, _auc, _ece, gate_decision
from .state import DATA_DIR, RESEARCH_DIR, ScanState

LABELS_DIR = DATA_DIR / "labels"
LABELS_DIR.mkdir(parents=True, exist_ok=True)


def _vector(f: dict) -> list[float]:
    return [
        f["snr"],
        math.log1p(f["aspect"]),
        f["jaccard"],
        f["r2"],
        f["center_fraction"],
        f["coherence"],
        math.log1p(f["area"]),
        f["circularity"],
        1.0 / max(1, f["n_peaks"]),
    ]


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


def _score_model():
    path = RESEARCH_DIR / "confidence_model.json"
    model = json.loads(path.read_text(encoding="utf-8"))
    w = [model["weights"]["intercept"]] + model["weights"]["features"]
    mu = model["standardization"]["mean"]
    sd = model["standardization"]["std"]
    return w, mu, sd


def refit_score(f: dict, model) -> float:
    w, mu, sd = model
    x = _vector(f)
    z = w[0] + sum(wi * ((xi - mi) / si) for wi, xi, mi, si in zip(w[1:], x, mu, sd))
    return _sigmoid(z)


def _pick(features):
    passing = [f for f in features if gate_decision(f, BASE)[0]]
    if not passing:
        return None
    return max(
        passing,
        key=lambda f: max(0.0, f["r2"]) * max(0.0, f["center_fraction"])
        * f["circularity"] / max(1.0, f["aspect"]),
    )


def export_queue() -> Path:
    exp = json.loads((RESEARCH_DIR / "experiments.json").read_text(encoding="utf-8"))
    ver = json.loads((RESEARCH_DIR / "experiments_verification.json").read_text(encoding="utf-8"))
    model = _score_model()

    # Map verification coordinates back to the candidate feature.
    neg_feats = {}
    for n in exp["negatives"]:
        f = _pick(n["features"])
        if f is not None:
            neg_feats[(round(f["lat"], 4), round(f["lon"], 4))] = (f, n["province"])
    pos_feats = {}
    for p in exp["positives"]:
        f = p.get("feature")
        if f is not None and gate_decision(f, BASE)[0]:
            pos_feats[(round(f["lat"], 4), round(f["lon"], 4))] = f

    rows = []
    for r in ver["results"]:
        key = (round(r["lat"], 4), round(r["lng"], 4))
        if r["kind"] == "neg":
            if r["bucket"] != "novel":
                continue
            f, province = neg_feats.get(key, (None, r["province"]))
            if f is None:
                continue
            rows.append(_row(f, "negative", "", province, r, model))
        else:
            f = pos_feats.get(key)
            if f is None:
                continue
            rows.append(_row(f, "positive", 1, "charted", r, model))

    rows.sort(key=lambda row: (row["source"] != "negative", -row["confidence"]))
    out = LABELS_DIR / "review_queue.csv"
    fields = list(rows[0].keys())
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {out} ({len(rows)} rows; {sum(1 for r in rows if r['source']=='negative')} negative queue)")
    return out


def _row(f, source, label, province, ver, model):
    return {
        "feature_id": ScanState.feature_id(f["lat"], f["lon"]),
        "source": source,
        "label": label,
        "province": province,
        "lat": round(f["lat"], 4),
        "lng": round(f["lon"], 4),
        "confidence": round(refit_score(f, model), 3),
        "r2": round(f["r2"], 3),
        "center_fraction": round(f["center_fraction"], 3),
        "aspect": round(f["aspect"], 3),
        "coherence": round(f["coherence"], 3),
        "circularity": round(f["circularity"], 3),
        "area_km2": round(f["area"], 1),
        "snr": round(f["snr"], 2),
        "sonar_fraction": ver.get("sonar"),
        "tid_direct": ver.get("tid_direct"),
        "verification_status": ver.get("status"),
        "notes": "",
    }


def score(path: Path, threshold: float = 0.35) -> dict:
    rows = []
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            raw = (row.get("label") or "").strip()
            if raw not in ("0", "1"):
                continue
            rows.append((int(raw), float(row["confidence"]), row.get("label_source") or ""))
    pos = [s for y, s, _ in rows if y == 1]
    neg = [s for y, s, _ in rows if y == 0]
    if not pos or not neg:
        raise SystemExit("need at least one 0 and one 1 label")
    curve = []
    for th in (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60):
        tp = sum(1 for s in pos if s >= th)
        fp = sum(1 for s in neg if s >= th)
        curve.append({
            "threshold": th,
            "recall": round(tp / len(pos), 3),
            "fp_rate": round(fp / len(neg), 3),
            "precision": round(tp / (tp + fp), 3) if (tp + fp) else None,
        })
    y = np.asarray([y for y, _, _ in rows], dtype=float)
    p = np.asarray([s for _, s, _ in rows], dtype=float)
    sources = {}
    for _, _, src in rows:
        sources[src or "unknown"] = sources.get(src or "unknown", 0) + 1
    out = {
        "labelled": len(rows),
        "positives": len(pos),
        "negatives": len(neg),
        "sources": sources,
        "auc": round(_auc(y, p), 4) if _auc(y, p) else None,
        "brier": round(float(sum((pi - yi) ** 2 for pi, yi in zip(p, y)) / len(y)), 4),
        "ece": round(_ece(y, p), 4),
        "threshold": threshold,
        "curve": curve,
        "note": "Catalog-labelled rows are known seamounts, not novel positives; use server.label_eval for the discovery benchmark.",
    }
    (LABELS_DIR / "label_score.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true", help="write data/labels/review_queue.csv")
    ap.add_argument("--score", default="", help="score a filled label CSV")
    args = ap.parse_args()
    if args.score:
        score(Path(args.score))
    else:
        export_queue()


if __name__ == "__main__":
    main()
