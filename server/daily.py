"""Daily research loop for the seamount scanner.

This is the seamount analogue of the MAG-generation cadence:

  1. agents crunch the day's scan (tiles, candidates, rejects);
  2. a failure-miner agent selects failed cases and writes manual case notes;
  3. a speed agent benchmarks the optimized path against a naive baseline;
  4. a research-director agent merges findings into a memo and seeds the next
     day's experiments.

The agents are deterministic Python workers in this build.  Each ``run`` method
returns a plain dict and is deliberately easy to replace with an LLM/agent
implementation later.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from seamount_pipeline.detect import DetectorConfig, find_candidates
from seamount_pipeline.gravity import fit_profile, invert_height, vgg_profile

from .state import RESEARCH_DIR, ScanState, utc_now

DAILY_DIR = RESEARCH_DIR / "daily"
IDEAS_PATH = RESEARCH_DIR / "ideas.jsonl"
LATEST_PATH = RESEARCH_DIR / "latest.json"
DAILY_DIR.mkdir(parents=True, exist_ok=True)
DEMO_REFRESH_SECONDS = int(os.getenv("DAILY_REFRESH_SECONDS", "300"))

HYPOTHESES = {
    "elongated": (
        "Fracture-zone, ridge, or abyssal-hill fabric misread as a cone.",
        "Tighten the aspect-ratio gate and add a structure-tensor orientation prior; re-score 20 similar cases.",
    ),
    "linear_fabric": (
        "The local VGG fabric is strongly linear: abyssal hills, a fracture-zone ridge, or spreading-ridge topography.",
        "Keep the structure-tensor gate, but test a lower coherence threshold on the 739 well-charted seamounts to measure recall loss.",
    ),
    "poor_gaussian_fit": (
        "A single elliptical Gaussian cannot represent the anomaly: multi-peak, irregular, or noise-dominated.",
        "Try a two-component Gaussian mixture or watershed split; do not lower R² globally without a holdout test.",
    ),
    "off_center_peak": (
        "The candidate centre is not the dominant peak: composite edifice, catalog offset, or a ridge shoulder.",
        "Re-centre on the local VGG maximum and re-run the Gaussian fit; compare with the nearest catalog summit.",
    ),
    "aligned_chain": (
        "A long line of similar candidates is more likely a fracture zone, ridge flank, or seamount lineament.",
        "Inspect the multibeam/GEBCO relief; retain only members that resolve as individual cones, not a continuous ridge.",
    ),
    "small_area": (
        "Sub-resolution edifice or short-wavelength noise.",
        "Lower the area threshold only for shallow targets; require a matching VGG width and a closed contour.",
    ),
    "low_circularity": (
        "Irregular or multi-peak edifice that the single-ellipse fit cannot capture.",
        "Run watershed segmentation and fit two ellipses before rejecting; compare against the 739 well-charted set.",
    ),
    "low_confidence": (
        "Ambiguous evidence: weak amplitude, poor fit, or thick sediment.",
        "Send to the curator queue; try a higher-fidelity 3-D forward model and GlobSed correction.",
    ),
    "known_catalog": (
        "The candidate matches an existing catalog entry; dedup is working.",
        "Use the match as a calibration positive; measure the height residual against SIO/SDUST.",
    ),
    "sampled_out": (
        "A valid candidate was throttled to keep the public feed readable.",
        "Keep it in the internal queue; measure how many throttled candidates survive review.",
    ),
    "no_candidate": (
        "Feature-poor or sediment-covered tile; possible TID 40-44 bias.",
        "Stratify by TID and sediment thickness; do not tune the global threshold on these tiles.",
    ),
    "flat_component": (
        "A broad, low-amplitude anomaly without a clear peak.",
        "Require a local maximum and a radial profile fit before treating it as an edifice.",
    ),
    "degenerate_ellipse": (
        "Unstable second-moment fit, usually a one-pixel or edge artifact.",
        "Discard; check tile-edge handling and the 1-degree halo.",
    ),
    "low_jaccard": (
        "The contour does not resemble the fitted ellipse; composite or irregular feature.",
        "Run watershed/mixture fitting before rejecting; compare with the 739 well-charted set.",
    ),
    "bad_width": (
        "The fitted width is outside the target range (0.8-15 km).",
        "Inspect the profile; a very narrow peak is often noise, a very broad one is a ridge or plateau.",
    ),
    "no_ocean_tile": (
        "The real VGG tile contains too much land/fill or too little variance.",
        "Skip the tile; check the land mask and tile bounds. Do not synthesize in real mode.",
    ),
    "duplicate_scan": (
        "The same candidate location was already found in an earlier pass.",
        "Keep the first discovery; use unique-cell dedup so repeated tiles do not inflate the count.",
    ),
    "direct_tid": (
        "The candidate footprint intersects GEBCO TID 10-17 direct-measurement cells.",
        "It is already mapped; reject for novelty. Check whether GEBCO incorporated the survey.",
    ),
    "sonar_covered": (
        "The candidate circle intersects a public GMRT multibeam swath polygon.",
        "It is already surveyed by public multibeam; reject for novelty, not for existence.",
    ),
}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _naive_peaks(z: np.ndarray, threshold: float = 12.0):
    """Deliberately naive pixel loop used as the speed baseline."""
    peaks = []
    h, w = z.shape
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            v = z[y, x]
            if v >= threshold and v == z[y - 1:y + 2, x - 1:x + 2].max():
                peaks.append((x, y, float(v)))
    return peaks


class FailureMinerAgent:
    name = "failure-miner"

    def run(self, state: ScanState) -> dict:
        failures = state.failures[-2500:]
        counts = state.failures_by_reason()
        rng = random.Random(7)
        sample = rng.sample(failures, min(5, len(failures))) if failures else []
        cases = []
        for i, f in enumerate(sample, 1):
            reason = str(f.get("reason", "unknown"))
            hypothesis, experiment = HYPOTHESES.get(
                reason,
                ("Unclassified failure.", "Inspect the VGG patch and add a reason code."),
            )
            cases.append({
                "case": f"F-{i:03d}",
                "reason": reason,
                "tile": f.get("tile"),
                "lon": f.get("lon"),
                "lat": f.get("lat"),
                "peak_e": round(f["peak_e"], 1) if f.get("peak_e") is not None else None,
                "area_km2": round(f.get("area_km2", 0.0), 1) if f.get("area_km2") is not None else None,
                "aspect_ratio": round(f.get("aspect_ratio", 0.0), 2) if f.get("aspect_ratio") is not None else None,
                "confidence": f.get("confidence"),
                "hypothesis": hypothesis,
                "experiment": experiment,
            })
        return {"total": len(failures), "by_reason": counts, "cases": cases}


class SpeedAgent:
    name = "speed-agent"

    def __init__(self, tile_factory):
        self.tile_factory = tile_factory

    def run(self) -> dict:
        tile, _ = self.tile_factory(0.0, 0.0, seed=42)
        cfg = DetectorConfig(pixel_km=1.85, lon0=-2.5, lat0=2.5)

        # Optimized: vectorized detector + analytic inversion.
        t0 = time.perf_counter()
        for _ in range(5):
            cands, _ = find_candidates(tile, cfg, return_rejects=True)
        opt_detect = (time.perf_counter() - t0) / 5.0
        t0 = time.perf_counter()
        for _ in range(200):
            invert_height(30.0, 3000.0, 4000.0)
        opt_inv = (time.perf_counter() - t0) / 200.0

        # Naive: pixel loop + grid-search profile inversion.
        t0 = time.perf_counter()
        naive_peaks_list = _naive_peaks(tile)
        naive_detect = time.perf_counter() - t0
        r = np.linspace(0.0, 20000.0, 20)
        gamma = vgg_profile(r, 1000.0, 2400.0, 4000.0, nk=600)
        t0 = time.perf_counter()
        fit_profile(r, gamma, 4000.0, nk=600)
        naive_inv = max(1e-6, time.perf_counter() - t0)

        n_candidates = max(1, len(cands))
        opt_total = opt_detect + n_candidates * opt_inv
        naive_total = naive_detect + n_candidates * naive_inv
        speedup = naive_total / max(opt_total, 1e-9)

        return {
            "optimized_ms": round(opt_total * 1000.0, 2),
            "optimized_detect_ms": round(opt_detect * 1000.0, 2),
            "optimized_invert_ms": round(opt_inv * 1000.0, 3),
            "naive_ms": round(naive_total * 1000.0, 2),
            "naive_detect_ms": round(naive_detect * 1000.0, 2),
            "naive_invert_ms": round(naive_inv * 1000.0, 2),
            "speedup": round(speedup, 2),
            "baseline": "pixel-loop peak finder + grid-search profile inversion",
            "target": "10-20x vs the manual VGG workflow (production target)",
            "candidates_in_tile": n_candidates,
            "naive_peaks": len(naive_peaks_list),
        }


class ResearchDirectorAgent:
    name = "research-director"

    def run(self, state: ScanState, failures: dict, speed: dict) -> dict:
        counts = failures["by_reason"]
        # Throttle and catalog matches are operational, not geological rejects.
        geo_counts = {
            k: v for k, v in counts.items()
            if k not in ("sampled_out", "known_catalog")
        }
        top_reason = next(iter(geo_counts), next(iter(counts), "no_candidate"))
        top_count = geo_counts.get(top_reason, counts.get(top_reason, 0))
        total_fail = failures["total"] or 1
        geo_total = sum(geo_counts.values())
        reject_rate = geo_total / max(geo_total + len(state.seen_cells), 1)

        experiments = [
            {
                "id": "EXP-001",
                "title": f"Attack the top reject class: {top_reason}",
                "rationale": f"{top_count} rejects ({100 * top_count / total_fail:.1f}% of the mined set).",
                "metric": "false-positive rate on 20 hand-checked cases",
            },
            {
                "id": "EXP-002",
                "title": "Add a structure-tensor orientation gate",
                "rationale": "Elongated fracture-zone/ridge fabric is the most common tectonic false positive.",
                "metric": "AUC seamount vs ridge/FZ on the holdout regions",
            },
            {
                "id": "EXP-003",
                "title": "Recalibrate the low-confidence band on the 739 well-charted set",
                "rationale": "Separate ambiguity from genuine low signal before changing the threshold.",
                "metric": "ECE and height MAE in the 0.4-0.7 confidence band",
            },
        ]

        memo = f"""# Daily Research Memo — {datetime.now(timezone.utc).date().isoformat()}

## Scan summary
- Tiles scanned: **{state.tiles_scanned}**
- Unique candidates emitted: **{len(state.seen_cells)}**
- Mined rejects: **{failures['total']}**
- Geological reject share: **{100 * reject_rate:.1f}%** (excludes throttle and catalog matches)
- Throttled candidates: **{counts.get('sampled_out', 0)}**
- Catalog matches: **{counts.get('known_catalog', 0)}**
- Current sector: **{state.sector.get('name')}** ({state.sector.get('lat'):.2f}, {state.sector.get('lng'):.2f})
- Mode: **{state.mode}**

## Failed-case mining
Top reason: **{top_reason}** ({top_count} cases).

| Case | Reason | Peak (E) | Area (km²) | Aspect | Hypothesis |
|---|---|---|---|---|---|
""" + "\n".join(
            f"| {c['case']} | {c['reason']} | {c['peak_e']} | {c['area_km2']} | {c['aspect_ratio']} | {c['hypothesis']} |"
            for c in failures["cases"]
        ) + f"""

## Speed
- Optimized path: **{speed['optimized_ms']} ms/tile**
- Naive baseline: **{speed['naive_ms']} ms/tile**
- Speedup: **{speed['speedup']}×** vs {speed['baseline']}
- Conservative production target: **10–20×** vs the manual VGG workflow.
- Optimized detection: {speed['optimized_detect_ms']} ms; analytic inversion: {speed['optimized_invert_ms']} ms/candidate.

## Tomorrow's experiments
""" + "\n".join(
            f"{e['id']} — **{e['title']}**  \n  Rationale: {e['rationale']}  \n  Metric: {e['metric']}"
            for e in experiments
        ) + f"""

## Open questions
- Does the 450 m target survive the 12 E threshold at 4-5 km depth, or do we need the depth-adaptive mode?
- How many `sampled_out` candidates would survive review if the public feed were not throttled?
- Which sediment fans dominate `no_candidate` tiles, and should they be excluded from the global denominator?
"""

        return {
            "experiments": experiments,
            "memo": memo,
            "reject_rate": round(reject_rate, 4),
            "top_reason": top_reason,
        }


class DailyResearchLoop:
    def __init__(self, state: ScanState, tile_factory):
        self.state = state
        self.failure_miner = FailureMinerAgent()
        self.speed_agent = SpeedAgent(tile_factory)
        self.director = ResearchDirectorAgent()

    def latest(self) -> dict | None:
        if LATEST_PATH.exists():
            try:
                return json.loads(LATEST_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
        return None

    def run_once(self, force: bool = False) -> dict:
        today = datetime.now(timezone.utc).date().isoformat()
        existing = self.latest()
        if existing and existing.get("date") == today and not force:
            return existing

        failures = self.failure_miner.run(self.state)
        speed = self.speed_agent.run()
        research = self.director.run(self.state, failures, speed)

        date_tag = datetime.now(timezone.utc).date().isoformat()
        memo_path = DAILY_DIR / f"{date_tag}.md"
        memo_path.write_text(research["memo"], encoding="utf-8")

        payload = {
            "date": date_tag,
            "generated_at": utc_now(),
            "scan": {
                "tiles": self.state.tiles_scanned,
                "candidates": len(self.state.seen_cells),
                "failures": failures["total"],
                "reject_rate": research["reject_rate"],
                "sector": self.state.sector,
                "top_reason": research["top_reason"],
            },
            "failures": failures,
            "speed": speed,
            "experiments": research["experiments"],
            "memo_path": str(memo_path),
        }
        LATEST_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        with IDEAS_PATH.open("a", encoding="utf-8") as fh:
            for e in research["experiments"]:
                fh.write(json.dumps({
                    "date": date_tag,
                    "id": e["id"],
                    "title": e["title"],
                    "rationale": e["rationale"],
                    "metric": e["metric"],
                    "status": "queued",
                }) + "\n")

        return payload

    async def run_forever(self) -> None:
        # Let the scanner produce a few tiles before the first memo.
        await asyncio.sleep(20)
        try:
            await asyncio.to_thread(self.run_once, True)
        except Exception as exc:
            print(f"[daily] initial run failed: {exc!r}", flush=True)

        if DEMO_REFRESH_SECONDS > 0:
            # Demo cadence: refresh the memo every few minutes so the UI shows
            # the loop in motion.  Set DAILY_REFRESH_SECONDS=0 for production.
            while True:
                await asyncio.sleep(DEMO_REFRESH_SECONDS)
                try:
                    await asyncio.to_thread(self.run_once, True)
                except Exception as exc:
                    print(f"[daily] demo refresh failed: {exc!r}", flush=True)
            return

        while True:
            now = datetime.now(timezone.utc)
            target = now.replace(hour=23, minute=55, second=0, microsecond=0)
            if target <= now:
                target = target + timedelta(days=1)
            await asyncio.sleep(max(60.0, (target - now).total_seconds()))
            try:
                await asyncio.to_thread(self.run_once, True)
            except Exception as exc:
                print(f"[daily] scheduled run failed: {exc!r}", flush=True)
