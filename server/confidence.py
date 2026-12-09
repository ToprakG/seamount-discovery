"""Refit confidence score from the labelled experiments.

The hand-weighted score is a ranking heuristic with placeholder inputs.  This
model is fitted on measured features from `server.experiments` and stored in
`data/research/confidence_model.json`.  It is a rank, not a calibrated
probability (ECE ~0.12 on the province set, ~0.22 on the 40-row review).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .state import RESEARCH_DIR


class RefitConfidence:
    FEATURES = [
        "snr", "log_aspect", "jaccard", "r2", "center_fraction",
        "coherence", "log_area", "circularity", "inverse_peaks",
    ]

    def __init__(self, path: Path | None = None):
        self.ok = False
        self.model = {}
        try:
            data = json.loads((path or (RESEARCH_DIR / "confidence_model.json")).read_text(encoding="utf-8"))
            self.w = np.array([data["weights"]["intercept"]] + data["weights"]["features"], dtype=float)
            self.mu = np.array(data["standardization"]["mean"], dtype=float)
            self.sd = np.array(data["standardization"]["std"], dtype=float)
            self.model = data
            self.ok = True
            print("[confidence] loaded refit model", flush=True)
        except Exception as exc:
            print(f"[confidence] refit model not available: {exc!r}", flush=True)

    def score(self, *, snr: float, aspect: float, jaccard: float, r2: float,
              center_fraction: float, coherence: float, area: float,
              circularity: float, n_peaks: int) -> float | None:
        if not self.ok:
            return None
        x = np.array([
            snr, math.log1p(max(1.0, aspect)), jaccard, r2, center_fraction,
            coherence, math.log1p(max(1.0, area)), circularity,
            1.0 / max(1, n_peaks),
        ])
        z = float(self.w[0] + np.sum(self.w[1:] * ((x - self.mu) / self.sd)))
        if z >= 0:
            return 1.0 / (1.0 + math.exp(-z))
        ez = math.exp(z)
        return ez / (1.0 + ez)
