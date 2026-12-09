"""Evaluate the refit confidence score on the reviewed negative set.

The 105-row queue exposed a sampling bug: 65 of the "residual novel" province
candidates are within 15 km of an SIO/KW catalog entry, so they are known
seamounts and the scanner would have rejected them by catalog. Only the 40
non-catalog candidates are valid negatives.

Positives are the 75 charted candidates that passed morphology in
`experiments.json`. Negatives are those 40 visual negatives. The catalog-known
province rows are reported separately and excluded from the FP score.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

from .experiments import BASE, _auc, _ece, _sigmoid, gate_decision
from .state import DATA_DIR, RESEARCH_DIR


def _model():
    m = json.loads((RESEARCH_DIR / "confidence_model.json").read_text(encoding="utf-8"))
    w = np.array([m["weights"]["intercept"]] + m["weights"]["features"])
    mu = np.array(m["standardization"]["mean"])
    sd = np.array(m["standardization"]["std"])
    return w, mu, sd


def _vec(f):
    return np.array([
        f["snr"], math.log1p(f["aspect"]), f["jaccard"], f["r2"],
        f["center_fraction"], f["coherence"], math.log1p(f["area"]),
        f["circularity"], 1.0 / max(1, f["n_peaks"]),
    ])


def _score(f, model):
    w, mu, sd = model
    return float(_sigmoid(w[0] + np.sum(w[1:] * ((_vec(f) - mu) / sd))))


def main() -> None:
    exp = json.loads((RESEARCH_DIR / "experiments.json").read_text(encoding="utf-8"))
    model = _model()

    # Full features for the negative queue candidates, keyed by coordinates.
    neg_map = {}
    for n in exp["negatives"]:
        passing = [f for f in n["features"] if gate_decision(f, BASE)[0]]
        if not passing:
            continue
        best = max(passing, key=lambda f: max(0.0, f["r2"]) * max(0.0, f["center_fraction"])
                   * f["circularity"] / max(1.0, f["aspect"]))
        neg_map[(round(best["lat"], 4), round(best["lon"], 4))] = best

    rows = list(csv.DictReader(open(DATA_DIR / "labels" / "evidence.csv", encoding="utf-8")))
    visual, catalog_known = [], []
    for r in rows:
        key = (round(float(r["lat"]), 4), round(float(r["lng"]), 4))
        f = neg_map.get(key)
        if f is None:
            continue
        (catalog_known if r["label_source"] == "catalog" else visual).append(f)

    positives = [
        p["feature"] for p in exp["positives"]
        if p.get("feature") and gate_decision(p["feature"], BASE)[0]
    ]
    print(f"positives {len(positives)}, visual negatives {len(visual)}, "
          f"catalog-known contaminants {len(catalog_known)}")

    ps = np.array([_score(f, model) for f in positives])
    ns = np.array([_score(f, model) for f in visual])
    y = np.r_[np.ones(len(ps)), np.zeros(len(ns))]
    p = np.r_[ps, ns]
    curve = []
    for th in (0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60):
        tp = int(np.sum(ps >= th))
        fp = int(np.sum(ns >= th))
        curve.append({
            "threshold": th,
            "recall": round(tp / max(1, len(ps)), 3),
            "fp_rate": round(fp / max(1, len(ns)), 3),
            "precision": round(tp / (tp + fp), 3) if (tp + fp) else None,
        })

    result = {
        "positives": len(positives),
        "negatives_visual": len(visual),
        "catalog_known_excluded": len(catalog_known),
        "auc": round(_auc(y, p), 4) if _auc(y, p) else None,
        "brier": round(float(np.mean((p - y) ** 2)), 4),
        "ece": round(_ece(y, p), 4),
        "positive_score_median": round(float(np.median(ps)), 3),
        "negative_score_median": round(float(np.median(ns)), 3),
        "speed_curve": curve,
        "note": (
            "Negatives are visual labels from 40 non-catalog province candidates; "
            "65 catalog-known rows were excluded. This is a weak-label benchmark, "
            "not independent ground truth."
        ),
    }
    out = RESEARCH_DIR / "label_eval.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
