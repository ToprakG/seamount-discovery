"""Three iteration experiments for the seamount filter.

The first calibration pass used only charted positives and live gate counters.
That cannot answer "what does each gate cost us, and how many false positives
does it catch?"  This script builds the missing labelled set and runs:

1. **Gate ablation** — disable each filter one at a time on charted positives
   and literature-backed negative provinces; report recall and tile-level
   false-positive rate.
2. **Threshold sweep** — R2 / centre-fraction / coherence grids; report the
   recall-vs-false-positive frontier.
3. **Confidence recalibration** — fit a logistic model on measured features,
   compare with the hand-weighted score using AUC / Brier / ECE, and pick a
   threshold at a target false-positive rate.

Negatives are *expected-negative provinces* (abyssal hills, fracture zones,
trench outer rises, margins, sediment fans) with all SIO/KW catalog entries
excluded within 20 km.  They are not hand-checked, but they are real ocean and
they are the provinces the literature says produce the false positives.

Run (scanner can stay up; this only reads the VGG grid):

    PYTHONPATH=src .venv/bin/python -m server.experiments \
        --positives 200 --per-province 15

Outputs ``data/research/experiments.json``.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from seamount_pipeline.detect import DetectorConfig, find_candidates, local_noise
from seamount_pipeline.filters import gaussian_fit_metrics, structure_tensor_metrics
from seamount_pipeline.gravity import invert_height
from seamount_pipeline.score import confidence

from .calibrate import VggReader
from .catalog import SioCatalog
from .state import RESEARCH_DIR

# lat0, lat1, lon0, lon1 — deliberately offshore boxes.
PROVINCES = {
    "EPR abyssal hills": (-12.0, -2.0, -112.0, -104.0),
    "Mid-Atlantic Ridge": (-20.0, -5.0, -32.0, -24.0),
    "Central Indian Ridge": (-30.0, -20.0, 70.0, 80.0),
    "Pacific-Antarctic Ridge": (-55.0, -45.0, -130.0, -115.0),
    "Clipperton FZ": (8.0, 12.0, -115.0, -105.0),
    "Mendocino FZ": (38.0, 42.0, -130.0, -124.0),
    "Romanche FZ": (-2.0, 2.0, -25.0, -15.0),
    "Owen FZ": (10.0, 16.0, 55.0, 60.0),
    "Tonga outer rise": (-26.0, -16.0, -172.0, -168.0),
    "Mariana outer rise": (11.0, 19.0, 148.0, 152.0),
    "Peru-Chile outer rise": (-28.0, -18.0, -74.0, -71.0),
    "Japan forearc": (33.0, 38.0, 144.0, 148.0),
    "Aleutian forearc": (50.0, 54.0, -175.0, -165.0),
    "Chile margin": (-40.0, -32.0, -78.0, -74.0),
    "Bengal fan": (8.0, 16.0, 86.0, 90.0),
    "Amazon fan": (2.0, 8.0, -48.0, -44.0),
    "Mississippi fan": (25.0, 28.0, -89.0, -85.0),
    "Congo fan": (-7.0, -2.0, 8.0, 12.0),
    "Indus fan": (15.0, 20.0, 64.0, 68.0),
    "Niger fan": (2.0, 6.0, 3.0, 7.0),
    "Nile fan": (32.0, 34.0, 29.0, 31.5),
}

# Current live filter configuration (keep in sync with filters.FilterConfig).
BASE = {
    "min_amplitude": 12.0,
    "min_area": 30.0,
    "max_aspect": 2.5,
    "min_circularity": 0.35,
    "min_jaccard": 0.60,
    "min_sigma": 0.8,
    "max_sigma": 15.0,
    "max_coherence": 0.70,
    "max_linear_aspect": 1.8,
    "min_r2": 0.35,
    "min_center": 0.45,
}

PERMISSIVE = dict(BASE)
PERMISSIVE.update({
    "min_area": 0.5,
    "max_aspect": 99.0,
    "min_circularity": 0.0,
    "min_jaccard": 0.0,
    "min_sigma": 0.0,
    "max_sigma": 1e9,
})


def gate_decision(f: dict, g: dict) -> tuple[bool, str]:
    if f["peak"] < g["min_amplitude"]:
        return False, "low_amplitude"
    if f["area"] < g["min_area"]:
        return False, "small_area"
    if f["aspect"] > g["max_aspect"]:
        return False, "elongated"
    if f["circularity"] < g["min_circularity"]:
        return False, "low_circularity"
    if f["jaccard"] < g["min_jaccard"]:
        return False, "low_jaccard"
    if not (g["min_sigma"] <= f["sigma"] <= g["max_sigma"]):
        return False, "bad_width"
    if f["coherence"] > g["max_coherence"] and f["aspect"] > g["max_linear_aspect"]:
        return False, "linear_fabric"
    if f["r2"] < g["min_r2"]:
        return False, "poor_gaussian_fit"
    if f["center_fraction"] < g["min_center"]:
        return False, "off_center_peak"
    return True, "pass"


def tile_candidates(reader: VggReader, lat: float, lng: float,
                    cap: int = 120, cat: SioCatalog | None = None) -> dict | None:
    tile = reader.read(lat, lng, deg=2.0)
    if tile is None:
        return None
    pixel_km = 1.852 * math.cos(math.radians(lat))
    lon0 = lng - 1.0 + 1.0 / 120.0
    lat0 = lat + 1.0 - 1.0 / 120.0
    cfg = DetectorConfig(
        pixel_km=pixel_km,
        lon0=lon0,
        lat0=lat0,
        pixel_deg=1.0 / 60.0,
        min_area_km2=PERMISSIVE["min_area"],
        max_aspect_ratio=PERMISSIVE["max_aspect"],
        min_circularity=PERMISSIVE["min_circularity"],
    )
    cands, _ = find_candidates(tile, cfg, return_rejects=True)
    noise = local_noise(tile)
    feats = []
    for c in cands:
        px = int(round((c.lon - cfg.lon0) / cfg.pixel_deg))
        py = int(round((cfg.lat0 - c.lat) / cfg.pixel_deg))
        aspect = max(1.0, c.aspect_ratio)
        sigma_px = max(1.0, c.sigma_km / pixel_km)
        sa = sigma_px * math.sqrt(aspect)
        sb = sigma_px / math.sqrt(aspect)
        st = structure_tensor_metrics(tile, px, py)
        gf = gaussian_fit_metrics(tile, px, py, sa, sb, c.azimuth_deg)
        feats.append({
            "lon": float(c.lon),
            "lat": float(c.lat),
            "peak": float(c.vgg_peak_e),
            "area": float(c.contour_area_km2),
            "aspect": float(c.aspect_ratio),
            "circularity": float(c.circularity),
            "jaccard": float(c.jaccard),
            "sigma": float(c.sigma_km),
            "n_peaks": int(c.n_peaks),
            "azimuth": float(c.azimuth_deg),
            "coherence": float(st["coherence"]),
            "r2": float(gf["r2"]),
            "center_fraction": float(gf["center_fraction"]),
            "snr": float(c.vgg_peak_e / max(noise, 1e-6)),
            "noise": float(noise),
        })
    if len(feats) > cap:
        feats.sort(key=lambda f: -f["peak"])
        feats = feats[:cap]
    if cat is not None and cat.index is not None:
        for f in feats:
            try:
                d = float(cat.index.nearest(f["lon"], f["lat"]).distance_km)
            except Exception:
                d = None
            f["catalog_km"] = None if d is None else round(d, 1)
            f["known_catalog"] = bool(d is not None and d <= 10.0)
    return {"lat": lat, "lng": lng, "noise": float(noise), "features": feats}


def nearest_feature(node: dict, lat: float, lng: float, tol: float = 0.25):
    """Best (highest-peak) candidate within tolerance, not merely the closest.

    A permissive detector can return a small noise bump beside the real edifice;
    picking the nearest one would understate recall.
    """
    best = None
    best_key = None
    for f in node["features"]:
        if abs(f["lat"] - lat) > tol or abs(f["lon"] - lng) > tol:
            continue
        d = (f["lat"] - lat) ** 2 + (f["lon"] - lng) ** 2
        key = (-f["peak"], d)
        if best_key is None or key < best_key:
            best_key = key
            best = f
    return best


def current_score(f: dict, lat: float, catalog_km: float) -> float:
    score, _ = confidence(
        delta_vgg_e=f["peak"] - 4.0,
        noise_e=max(1.0, f["noise"]),
        aspect_ratio=f["aspect"],
        jaccard=f["jaccard"],
        fit_r2=max(0.0, f["r2"]),
        base_depth_m=4000.0,
        lat_deg=lat,
        distance_to_track_km=30.0,
        distance_to_catalog_km=catalog_km,
        sediment_thickness_m=200.0,
    )
    return score


def sample_negatives(reader: VggReader, cat: SioCatalog, per: int,
                     rng: random.Random) -> list[dict]:
    out = []
    seen = set()
    for name, (la0, la1, lo0, lo1) in PROVINCES.items():
        got = 0
        tries = 0
        while got < per and tries < per * 8:
            tries += 1
            lat = rng.uniform(la0, la1)
            lng = rng.uniform(lo0, lo1)
            key = (round(lat * 2), round(lng * 2))
            if key in seen:
                continue
            if cat.index is not None and cat.index.nearest(lng, lat).distance_km < 20.0:
                continue
            node = tile_candidates(reader, lat, lng, cat=cat)
            if node is None:
                continue
            seen.add(key)
            node["province"] = name
            out.append(node)
            got += 1
        print(f"  {name:<26} {got}/{per}", flush=True)
    return out


def sample_positives(reader: VggReader, cat: SioCatalog, n: int,
                     rng: random.Random) -> list[dict]:
    idx = np.where((cat.charted) & (cat.height >= 450) & (cat.height <= 2500))[0]
    picked = rng.sample(list(idx), min(n, len(idx)))
    out = []
    for i in picked:
        lat, lng = float(cat.lat[i]), float(cat.lon[i])
        node = tile_candidates(reader, lat, lng, cat=cat)
        if node is None:
            continue
        f = nearest_feature(node, lat, lng)
        depth = abs(float(cat.depth[i])) or 4000.0
        item = {
            "lat": lat,
            "lng": lng,
            "label_height": float(cat.height[i]),
            "depth": depth,
            "detected": f is not None,
            "feature": f,
        }
        if f is not None:
            sigma_km = max(1.2, min(10.0, f["sigma"]))
            delta = max(6.0, f["peak"] - 4.0)
            h = invert_height(delta, sigma_km * 1000.0, depth)
            if not math.isfinite(h):
                h = 1000.0
            h = max(450.0, min(3000.0, h))
            item["height_error"] = abs(h - float(cat.height[i]))
            item["score"] = current_score(f, lat, 30.0)
        out.append(item)
    return out


def evaluate(positives: list[dict], negatives: list[dict], gates: dict) -> dict:
    tp = sum(1 for p in positives if p["feature"] and gate_decision(p["feature"], gates)[0])
    fp_tiles = 0
    for n in negatives:
        if any(
            gate_decision(f, gates)[0] and not f.get("known_catalog")
            for f in n["features"]
        ):
            fp_tiles += 1
    return {
        "recall": round(tp / len(positives), 4) if positives else 0.0,
        "tp": tp,
        "fp_tile_rate": round(fp_tiles / len(negatives), 4) if negatives else 0.0,
        "fp_tiles": fp_tiles,
    }


def ablation(positives: list[dict], negatives: list[dict]) -> dict:
    base = evaluate(positives, negatives, BASE)
    out = {"baseline": base, "gates": {}}
    for name, loose in [
        ("amplitude", {"min_amplitude": 0.0}),
        ("area", {"min_area": 0.0}),
        ("aspect", {"max_aspect": 99.0}),
        ("circularity", {"min_circularity": 0.0}),
        ("jaccard", {"min_jaccard": 0.0}),
        ("width", {"min_sigma": 0.0, "max_sigma": 1e9}),
        ("linear_fabric", {"max_coherence": 2.0}),
        ("gaussian_r2", {"min_r2": -1.0}),
        ("center_fraction", {"min_center": -1.0}),
    ]:
        g = dict(BASE)
        g.update(loose)
        res = evaluate(positives, negatives, g)
        res["recall_delta"] = round(res["recall"] - base["recall"], 4)
        res["fp_delta"] = round(res["fp_tile_rate"] - base["fp_tile_rate"], 4)
        out["gates"][name] = res
    return out


def sweep(positives: list[dict], negatives: list[dict]) -> dict:
    r2s = [0.20, 0.25, 0.30, 0.35, 0.40, 0.50]
    centers = [0.30, 0.35, 0.40, 0.45, 0.50]
    cohs = [0.60, 0.70, 0.80]
    rows = []
    for r2 in r2s:
        for c in centers:
            g = dict(BASE)
            g.update({"min_r2": r2, "min_center": c})
            res = evaluate(positives, negatives, g)
            rows.append({"r2": r2, "center": c, **res})
    best = sorted(rows, key=lambda r: (-(r["recall"] - r["fp_tile_rate"])))[:12]
    coh_rows = []
    for coh in cohs:
        g = dict(BASE)
        g["max_coherence"] = coh
        coh_rows.append({"coherence": coh, **evaluate(positives, negatives, g)})
    return {"r2_center": rows, "best": best, "coherence": coh_rows}


def _fit_logistic(x: np.ndarray, y: np.ndarray, l2: float = 1.0,
                  weights: np.ndarray | None = None) -> np.ndarray:
    n, d = x.shape
    xb = np.hstack([np.ones((n, 1)), x])
    sw = weights if weights is not None else np.ones(n)

    def nll(w):
        z = xb @ w
        return float(np.average(np.logaddexp(0.0, z) - y * z, weights=sw)
                     + 0.5 * l2 * np.sum(w[1:] ** 2) / n)

    res = minimize(nll, np.zeros(d + 1), method="L-BFGS-B")
    return res.x


def _match_prior(w: np.ndarray, xb: np.ndarray, target: float) -> np.ndarray:
    """Shift the intercept so mean predicted probability matches the label prior."""
    lo, hi = -30.0, 30.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if float(_sigmoid(xb @ w + mid).mean()) < target:
            lo = mid
        else:
            hi = mid
    out = w.copy()
    out[0] += 0.5 * (lo + hi)
    return out


def _sigmoid(z):
    out = np.empty_like(z, dtype=float)
    pos = z >= 0
    out[pos] = 1.0 / (1.0 + np.exp(-z[pos]))
    ez = np.exp(z[~pos])
    out[~pos] = ez / (1.0 + ez)
    return out


def _auc(y, s):
    order = np.argsort(s)
    ranks = np.empty(len(s), float)
    ranks[order] = np.arange(1, len(s) + 1)
    n1 = int(np.sum(y == 1))
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return None
    return float((np.sum(ranks[y == 1]) - n1 * (n1 + 1) / 2) / (n1 * n0))


def _ece(y, p, bins=10):
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        m = (p >= lo) & (p < hi if i < bins - 1 else p <= hi)
        if not np.any(m):
            continue
        total += np.sum(m) * abs(np.mean(y[m]) - np.mean(p[m]))
    return float(total / len(y))


def calibrate(positives: list[dict], negatives: list[dict]) -> dict:
    # Negative example = most cone-like candidate that survives today's gates.
    # The hand-weighted score is near-constant here (placeholder track/depth),
    # so rank by measured morphology instead.
    neg_feats = []
    for n in negatives:
        passing = [
            f for f in n["features"]
            if gate_decision(f, BASE)[0] and not f.get("known_catalog")
        ]
        if not passing:
            continue
        best = max(
            passing,
            key=lambda f: max(0.0, f["r2"]) * max(0.0, f["center_fraction"])
            * f["circularity"] / max(1.0, f["aspect"]),
        )
        neg_feats.append(best)
    pos_feats = [p["feature"] for p in positives if p["feature"] and gate_decision(p["feature"], BASE)[0]]
    print(f"  calibration set: {len(pos_feats)} positive candidates, {len(neg_feats)} negative candidates", flush=True)

    def vector(f, lat):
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

    rng = np.random.default_rng(7)
    pos_idx = rng.permutation(len(pos_feats))
    neg_idx = rng.permutation(len(neg_feats))
    p_cut = int(0.7 * len(pos_idx))
    n_cut = int(0.7 * len(neg_idx))
    train = [("pos", pos_feats[i]) for i in pos_idx[:p_cut]] + \
            [("neg", neg_feats[i]) for i in neg_idx[:n_cut]]
    test = [("pos", pos_feats[i]) for i in pos_idx[p_cut:]] + \
           [("neg", neg_feats[i]) for i in neg_idx[n_cut:]]

    xtr = np.array([vector(f, 0.0) for _, f in train])
    ytr = np.array([1.0 if lab == "pos" else 0.0 for lab, _ in train])
    mu = xtr.mean(axis=0)
    sd = xtr.std(axis=0)
    sd[sd < 1e-9] = 1.0
    xz = (xtr - mu) / sd
    n1 = float(ytr.sum())
    n0 = float(len(ytr) - n1)
    sw = np.where(ytr == 1.0, len(ytr) / (2.0 * max(n1, 1.0)),
                  len(ytr) / (2.0 * max(n0, 1.0)))
    w = _fit_logistic(xz, ytr, weights=sw)
    w = _match_prior(w, np.hstack([np.ones((len(xz), 1)), xz]), float(ytr.mean()))

    xte = np.array([vector(f, 0.0) for _, f in test])
    yte = np.array([1.0 if lab == "pos" else 0.0 for lab, _ in test])
    p_new = _sigmoid(np.hstack([np.ones((len(xte), 1)), (xte - mu) / sd]) @ w)
    p_old = np.array([current_score(f, 0.0, 30.0) for _, f in test])

    curve = []
    for th in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45,
               0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95):
        pos_keep = float(np.mean(p_new[yte == 1] >= th)) if np.any(yte == 1) else None
        fp = float(np.mean(p_new[yte == 0] >= th)) if np.any(yte == 0) else None
        curve.append({"threshold": th, "recall": pos_keep, "fp_rate": fp})

    # Pick the highest-recall threshold with FP <= 10% on the test split.
    pick = None
    for row in curve:
        if row["fp_rate"] is not None and row["fp_rate"] <= 0.10:
            if pick is None or row["recall"] > pick["recall"]:
                pick = row

    return {
        "n_train": len(train),
        "n_test": len(test),
        "weights": {
            "intercept": float(w[0]),
            "features": [round(float(v), 4) for v in w[1:]],
        },
        "feature_names": [
            "snr", "log_aspect", "jaccard", "r2", "center_fraction",
            "coherence", "log_area", "circularity", "inverse_peaks",
        ],
        "standardization": {"mean": [round(float(v), 4) for v in mu],
                            "std": [round(float(v), 4) for v in sd]},
        "auc_new": round(_auc(yte, p_new), 4) if _auc(yte, p_new) else None,
        "auc_current": round(_auc(yte, p_old), 4) if _auc(yte, p_old) else None,
        "brier_new": round(float(np.mean((p_new - yte) ** 2)), 4),
        "brier_current": round(float(np.mean((p_old - yte) ** 2)), 4),
        "ece_new": round(_ece(yte, p_new), 4),
        "ece_current": round(_ece(yte, p_old), 4),
        "threshold_curve": curve,
        "recommended_threshold": pick["threshold"] if pick else None,
        "recommended": pick,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--positives", type=int, default=200)
    ap.add_argument("--per-province", type=int, default=15)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(RESEARCH_DIR / "experiments.json"))
    args = ap.parse_args()

    rng = random.Random(args.seed)
    cat = SioCatalog()
    if cat.index is None:
        raise SystemExit("SIO catalog not staged")
    reader = VggReader()
    t0 = time.time()

    print(f"sampling {args.positives} charted positives", flush=True)
    positives = sample_positives(reader, cat, args.positives, rng)
    print(f"  kept {len(positives)} positives", flush=True)
    print(f"sampling negatives: {args.per_province} per province", flush=True)
    negatives = sample_negatives(reader, cat, args.per_province, rng)

    ab = ablation(positives, negatives)
    sw = sweep(positives, negatives)
    cal = calibrate(positives, negatives)

    det = sum(1 for p in positives if p["detected"])
    heights = [p["height_error"] for p in positives if "height_error" in p]
    provinces = {}
    for n in negatives:
        name = n["province"]
        row = provinces.setdefault(name, {"tiles": 0, "fp_tiles": 0, "candidates": 0})
        row["tiles"] += 1
        row["candidates"] += len(n["features"])
        if any(gate_decision(f, BASE)[0] for f in n["features"]):
            row["fp_tiles"] += 1
    for row in provinces.values():
        row["fp_tile_rate"] = round(row["fp_tiles"] / row["tiles"], 3) if row["tiles"] else 0.0
        row["mean_candidates"] = round(row["candidates"] / row["tiles"], 1) if row["tiles"] else 0.0
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "runtime_s": round(time.time() - t0, 1),
        "positive_source": "SIO/KW charted entries (proxy)",
        "negative_source": "expected-negative provinces; catalog entries within 20 km excluded",
        "n_positives": len(positives),
        "n_negative_tiles": len(negatives),
        "detection_rate": round(det / len(positives), 4) if positives else None,
        "height_mae_m": round(float(np.mean(heights)), 1) if heights else None,
        "height_p90_m": round(float(np.percentile(heights, 90)), 1) if heights else None,
        "provinces": provinces,
        "gate_stats": {
            "positive_reject": _reason_counts(p["feature"] for p in positives if p["feature"]),
            "negative_candidate_reject": _reason_counts(
                f for n in negatives for f in n["features"]
            ),
        },
        "ablation": ab,
        "sweep": sw,
        "calibration": cal,
        "positives": positives,
        "negatives": negatives,
    }
    out = Path(args.out)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "n_positives": result["n_positives"],
        "n_negative_tiles": result["n_negative_tiles"],
        "detection_rate": result["detection_rate"],
        "height_mae_m": result["height_mae_m"],
        "baseline": ab["baseline"],
        "auc_new": cal["auc_new"],
        "auc_current": cal["auc_current"],
        "recommended": cal["recommended"],
    }, indent=2))
    print(f"\nwrote {out}")


def _reason_counts(feats) -> dict:
    counts: dict[str, int] = {}
    for f in feats:
        ok, reason = gate_decision(f, BASE)
        if not ok:
            counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


if __name__ == "__main__":
    main()
