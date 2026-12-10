"""Calibrated ranker for sonar-verified seamount candidates.

Experiment:
  * train on 714 candidates that already have a sonar measurement
    (152 confirmed, 561 rejected shapes),
  * validate with spatial-block CV by survey tile,
  * test on the independent 264-candidate random audit,
  * compare with the pipeline's hand score.

Features are multi-physics and available for the full 9,442 pool:
VGG peak/SNR/offset, gravity height, sediment, plate distance, magnetic
amplitude/offset, depth, catalog gap, and the hand score.

Outputs:
  data/candidates/ranker_scores.csv
  data/candidates/ranker_report.json
"""

from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
OUT_SCORES = CAND / "ranker_scores.csv"
OUT_REPORT = CAND / "ranker_report.json"

FEATURES = ["log_h", "log_vgg", "vgg_snr", "vgg_off", "log_sed", "plate",
            "log_mag", "mag_off", "depth_km", "log_gap", "score"]


def num(v, default=np.nan):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def feat(row: dict) -> list[float]:
    h = max(1.0, num(row.get("height_m") or row.get("height")))
    vgg = max(0.1, num(row.get("vgg_peak_e") or row.get("vgg")))
    snr = num(row.get("vgg_snr"))
    off = num(row.get("vgg_offset_deg"))
    sed = max(0.0, num(row.get("sed_m")))
    plate = num(row.get("plate_km"))
    mag = max(0.1, num(row.get("mag_ptp_nt")))
    moff = num(row.get("mag_offset_deg"))
    depth = abs(num(row.get("depth_m"), 3500.0)) / 1000.0
    gap = max(1.0, num(row.get("catalog_km") or 30.0))
    score = num(row.get("score") or row.get("confidence"), 0.5)
    return [math.log1p(h), math.log1p(vgg), snr, off, math.log1p(sed), plate,
            math.log1p(mag), moff, depth, math.log1p(gap), score]


def auc(y: np.ndarray, p: np.ndarray) -> float:
    pos = p[y == 1]
    neg = p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    order = np.argsort(p)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(p) + 1)
    return float((ranks[y == 1].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def precision_at(y: np.ndarray, p: np.ndarray, k: int) -> float:
    idx = np.argsort(-p)[:k]
    return float(y[idx].mean()) if k else float("nan")


def fit_logistic(X: np.ndarray, y: np.ndarray, l2: float = 2.0) -> np.ndarray:
    Xb = np.column_stack([np.ones(len(X)), X])

    def nll(w):
        z = Xb @ w
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        ll = -np.mean(y * np.log(p + 1e-9) + (1 - y) * np.log(1 - p + 1e-9))
        return ll + l2 / (2 * len(X)) * np.sum(w[1:] ** 2)

    def grad(w):
        z = Xb @ w
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = Xb.T @ (p - y) / len(X)
        g[1:] += l2 / len(X) * w[1:]
        return g

    res = minimize(nll, np.zeros(Xb.shape[1]), jac=grad, method="L-BFGS-B",
                   options={"maxiter": 500})
    return res.x


def predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    Xb = np.column_stack([np.ones(len(X)), X])
    z = Xb @ w
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def prep(train: list[list[float]], test: list[list[float]]):
    A = np.asarray(train, dtype=float)
    B = np.asarray(test, dtype=float)
    med = np.nanmedian(A, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    A = np.where(np.isfinite(A), A, med)
    B = np.where(np.isfinite(B), B, med)
    mu = A.mean(axis=0)
    sd = A.std(axis=0)
    sd[sd == 0] = 1.0
    return (A - mu) / sd, (B - mu) / sd


def main() -> None:
    geo = {}
    for r in csv.DictReader((CAND / "global_geophysics.csv").open()):
        geo[r["feature_id"]] = r

    sonar = []
    for line in (CAND / "sonar_confirmed.jsonl").open():
        if not line.strip():
            continue
        r = json.loads(line)
        m = r.get("sonar_check") or {}
        if m.get("sonar_status") not in ("sonar_confirmed", "rejected_shape"):
            continue
        row = dict(geo.get(r["feature_id"], {}))
        row.setdefault("height_m", r.get("height"))
        row.setdefault("vgg", r.get("vgg"))
        row.setdefault("score", r.get("confidence"))
        row["_label"] = 1 if m["sonar_status"] == "sonar_confirmed" else 0
        row["_tile"] = r.get("tile") or "NA"
        sonar.append(row)

    audit = []
    for r in csv.DictReader((CAND / "audit_ocean_1500.csv").open()):
        if r.get("measured") != "True":
            continue
        row = dict(geo.get(r["feature_id"], {}))
        row.setdefault("height_m", r.get("height"))
        row.setdefault("score", r.get("score"))
        row["_label"] = 1 if r.get("confirmed_kernel") == "True" else 0
        audit.append(row)

    Xs = [feat(r) for r in sonar]
    ys = np.array([r["_label"] for r in sonar])
    Xa = [feat(r) for r in audit]
    ya = np.array([r["_label"] for r in audit])
    print(f"train {len(ys)} ({ys.sum()} pos); audit {len(ya)} ({ya.sum()} pos)")

    # spatial CV by tile
    tiles = sorted({r["_tile"] for r in sonar})
    fold = {t: i % 5 for i, t in enumerate(tiles)}
    folds = defaultdict(list)
    for i, r in enumerate(sonar):
        folds[fold[r["_tile"]]].append(i)
    cv_auc = []
    for k in range(5):
        test_idx = folds[k]
        train_idx = [i for i in range(len(sonar)) if i not in test_idx]
        Xtr, Xte = prep([Xs[i] for i in train_idx], [Xs[i] for i in test_idx])
        w = fit_logistic(Xtr, ys[train_idx])
        p = predict(w, Xte)
        cv_auc.append(auc(ys[test_idx], p))
    print("CV AUC", [round(a, 3) for a in cv_auc], "mean", round(float(np.mean(cv_auc)), 3))

    # final model + external audit
    Xtr, Xte = prep(Xs, Xa)
    w = fit_logistic(Xtr, ys)
    pa = predict(w, Xte)
    model_auc = auc(ya, pa)
    base = np.array([num(r.get("score"), 0.5) for r in audit])
    base_auc = auc(ya, base)
    print(f"external AUC model {model_auc:.3f}; hand score {base_auc:.3f}")
    print(f"precision@20 model {precision_at(ya, pa, 20):.3f}; "
          f"hand {precision_at(ya, base, 20):.3f}")
    print(f"precision@42 model {precision_at(ya, pa, 42):.3f}; "
          f"hand {precision_at(ya, base, 42):.3f}")

    # calibration bins
    bins = []
    for lo, hi in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)]:
        m = (pa >= lo) & (pa < hi)
        if m.sum():
            bins.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()),
                         "pred": round(float(pa[m].mean()), 3),
                         "obs": round(float(ya[m].mean()), 3)})

    # score the full pool
    pool = list(csv.DictReader((CAND / "global_geophysics.csv").open()))
    Xp = [feat(r) for r in pool]
    _, Xpn = prep(Xs, Xp)
    pp = predict(w, Xpn)
    order = np.argsort(-pp)
    with OUT_SCORES.open("w", newline="", encoding="utf-8") as fh:
        wcsv = csv.DictWriter(fh, fieldnames=["rank", "feature_id", "lat", "lng",
                                              "probability", "height_m", "vgg_peak_e",
                                              "sed_m", "plate_km", "catalog_km", "score"])
        wcsv.writeheader()
        for rank, i in enumerate(order, 1):
            r = pool[i]
            wcsv.writerow({"rank": rank, "feature_id": r["feature_id"],
                           "lat": r["lat"], "lng": r["lng"],
                           "probability": round(float(pp[i]), 4),
                           "height_m": r["height_m"], "vgg_peak_e": r["vgg_peak_e"],
                           "sed_m": r["sed_m"], "plate_km": r["plate_km"],
                           "catalog_km": r["catalog_km"], "score": r["score"]})

    report = {
        "train": {"n": int(len(ys)), "positive": int(ys.sum())},
        "audit": {"n": int(len(ya)), "positive": int(ya.sum())},
        "cv_auc_mean": round(float(np.mean(cv_auc)), 4),
        "cv_auc_folds": [round(float(a), 4) for a in cv_auc],
        "external_auc_model": round(model_auc, 4),
        "external_auc_hand": round(base_auc, 4),
        "precision_at_20": {"model": round(precision_at(ya, pa, 20), 4),
                            "hand": round(precision_at(ya, base, 20), 4)},
        "precision_at_42": {"model": round(precision_at(ya, pa, 42), 4),
                            "hand": round(precision_at(ya, base, 42), 4)},
        "calibration": bins,
        "weights": {name: round(float(v), 4) for name, v in zip(FEATURES, w[1:])},
        "intercept": round(float(w[0]), 4),
        "note": "Trained on sonar-measured candidates; tested on the independent audit.",
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
