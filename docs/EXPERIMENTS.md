# Iteration Experiments — 2026-12-05

## Delivery status

| Track | Delivered |
|---|---|
| P0 incremental reconcile | `--resume`, parallel workers, merge `seen_cells`; full run: 40,252 records → **5,785 unique**, 5,734 verified, **0 pending** |
| P1 recall-first canary | live **shadow** counters (hand + refit) in `/v1/filters`; `SEAMOUNT_CONFIDENCE=refit` canary switch |
| P2 labels | 105 residual candidates reviewed: **65 catalog-known**, **40 visual negatives**; `server.labels`, `server.label_eval`, `docs/LABELING.md` |
| P3 height | ETOPO 2022 0.25° grid wired in; MAE 616 → 580 m; best is still ~575 m |
| P4 verification | persistent cache, CSB layer, DDB/CSB timestamps, TID concurrency cap |
| P5 product | stable `feature_id`, `/v1/stats`, `/v1/review`, CSV/GeoJSON exports |

## Labelled set — and a sampling bug

| Set | Construction |
|---|---|
| Positives | 200 random **charted** SIO/KW entries, 450–2,500 m; best-peak match within 0.25° |
| Negatives | 315 tiles across 21 expected-negative provinces; catalog entries within 20 km **of the tile centre** excluded |
| Label review | the 105 residual candidates were inspected: 65 are within 15 km of an SIO/KW entry, 40 are not |

The original sampler only excluded catalog entries near the **tile centre**. Candidates elsewhere in the 2° tile can still be catalog-known. The corrected experiment excludes any **candidate** within 10 km of an SIO/KW entry (`known_catalog`), which drops the gate-level FP rate from **74.0% to 45.7%**. The 65 catalog-known rows are not novel discoveries; the scanner would reject them at the catalog gate.

Detection is unchanged: **88.5%** of charted features have a candidate within 0.25°. Height MAE **539 m** (P90 901 m).

## 1. Gate ablation (catalog-corrected)

Baseline: **recall 0.375** (75/200), **false-positive tile rate 0.457** (144/315).

| Gate disabled | Recall | Δ recall | FP tile rate | Δ FP |
|---|---:|---:|---:|---:|
| amplitude | 0.375 | 0.000 | 0.457 | 0.000 |
| area | 0.380 | +0.005 | 0.552 | **+0.095** |
| aspect | 0.405 | +0.030 | 0.508 | +0.051 |
| circularity | 0.375 | 0.000 | 0.457 | 0.000 |
| Jaccard | 0.375 | 0.000 | 0.457 | 0.000 |
| width | 0.375 | 0.000 | 0.457 | 0.000 |
| linear fabric | 0.440 | **+0.065** | 0.467 | +0.010 |
| Gaussian R² | 0.405 | +0.030 | **0.679** | **+0.222** |
| centre fraction | 0.380 | +0.005 | 0.457 | 0.000 |

Positive rejects: `elongated` 69, `linear_fabric` 15, `poor_gaussian_fit` 10,
`small_area` 4, `low_circularity` 3, `off_center_peak` 1.

- **R² is the strongest FP suppressor** (+22 points when disabled) and costs
  little recall. Keep it.
- **Linear fabric is the biggest recall gain** (+6.5 points) at almost no FP
  cost. Relaxing coherence is the safest single change.
- The gates still act as a conjunction; no single threshold is the lever.

## 2. Threshold sweep

R² × centre-fraction grid (aspect 2.5, coherence 0.70):

| R² | centre | recall | FP tile |
|---:|---:|---:|---:|
| 0.35 | 0.45 (current) | 0.375 | 0.457 |
| 0.50 | 0.30–0.50 | 0.270 | **0.251** |

Coherence sweep: 0.60 → 0.355 / 0.448, 0.70 → 0.375 / 0.457,
0.80 → **0.420 / 0.464**.

Tuning alone still buys little. The useful move is the confidence stage and
catalog/verification, not another morphology threshold.

## 3. Confidence recalibration (catalog-corrected)

| Score | AUC | Brier | ECE |
|---|---:|---:|---:|
| Current hand weights | 0.632 | 0.610 | 0.623 |
| Refit logistic (9 measured features) | **0.668** | **0.195** | **0.124** |

Threshold curve on the 30% test split:

| Threshold | Recall | FP rate |
|---:|---:|---:|
| 0.30 | 0.565 | 0.295 |
| 0.35 | 0.522 | 0.250 |
| 0.40 | 0.478 | 0.205 |
| 0.50 | 0.391 | 0.136 |
| 0.60 | 0.391 | 0.045 |
| 0.80 | 0.261 | 0.000 |

On the cleaner label set the useful operating points are **0.5** (precision
94.7%, recall 48%) and **0.6** (precision 97.1%, recall 44%). **0.35 is too
permissive** once the catalog contaminants are removed.

## 4. Verification: what it actually removes

The earlier 54.9% "already surveyed" figure was computed on the contaminated
233-candidate set. Of the 105 residual candidates reviewed, **65 are
catalog-known** and **40 are visual negatives**; all 40 are novel (no public
sonar, no direct TID). So:

- **Catalog matching** is what removes most contaminants (65/105).
- **Sonar/TID** removes surveyed candidates earlier in the funnel, but the
  residual novel false positives are not removed by coverage.
- Do **not** quote 54.9% as the FP removal rate. It is a coverage rate on a set
  that included catalog-known features.

Coverage still matters for the feed (it prevents re-emitting known-surveyed
areas), but it is not a precision fix for the residual.

## 5. Combined operating points (catalog-corrected)

Morphology → refit confidence. "Recall" is the fraction of 200 charted
positives recovered end-to-end. "FP" is the fraction of 315 province tiles with
a non-catalog candidate above the confidence threshold.

| Morphology | Gate recall | Gate FP | Recall @0.5 | FP @0.5 | Recall @0.6 | FP @0.6 |
|---|---:|---:|---:|---:|---:|---:|
| current | 0.375 | 0.457 | 0.180 | **0.083** | 0.165 | **0.051** |
| balanced | 0.455 | 0.495 | 0.215 | 0.108 | 0.190 | 0.073 |
| recall-first | 0.525 | 0.568 | **0.235** | 0.171 | 0.205 | 0.117 |

The earlier "recall-first doubles recall at the same FP" result does **not**
survive catalog correction. Recall-first now costs 2× the FP at 0.5. The
**balanced** profile is the better canary; current + 0.5 is the precision
operating point.

## 6. Height: depth prior is not the main error

On 200 charted positives (86 with an ETOPO cell):

| Base-depth source | Height MAE | P90 |
|---|---:|---:|
| SIO/KW catalog 90 km median | 575.4 m | 1,067 m |
| ETOPO 2022 0.25° 1° median | 579.7 m | 1,037 m |
| Constant 4,000 m prior | 616.3 m | 1,063 m |

ETOPO replaces the prior and is wired into the scanner, but only buys ~37 m.
The error is the detector width/profile fit. Do not expect 300 m from a better
depth grid alone.

## 7. Label review and model check

`server.label_review` produces contact sheets and an evidence table;
the 105 rows were labelled as:

| Label source | Count | Meaning |
|---|---:|---|
| catalog | 65 | within 15 km of SIO/KW with height ratio 0.5–2.0 |
| visual | 40 | no catalog match; patch is linear/broad/multi-lobe, not an isolated cone |

Evaluating the **retrained** model on 75 charted positives vs the 40 visual
negatives (`server.label_eval`):

| Metric | Result |
|---|---:|
| AUC | **0.800** |
| Brier | 0.227 |
| ECE | 0.222 |
| Precision @0.35 | 0.845 (recall 0.653) |
| Precision @0.50 | **0.947** (recall 0.480) |
| Precision @0.60 | **0.971** (recall 0.440) |

The ranking improved materially after removing catalog contaminants. The
probabilities are still not calibrated (ECE 0.22); use the score as a rank, not
as a probability. The model is in `data/research/confidence_model.json`.

This is a **weak-label benchmark**: 40 negatives is small and the labels come
from the same VGG field the model sees. It is better than the contaminated
province set, not a substitute for independent hand labels.

## What to change next

1. **Canary balanced + refit 0.5**, not recall-first. Expected 21.5% label
   recall at 10.8% province FP, with catalog filtering removing the 65
   known contaminants. Run with
   `SEAMOUNT_FILTER_PROFILE=balanced SEAMOUNT_CONFIDENCE=refit SEAMOUNT_CONF_THRESHOLD=0.5`.
2. **Expand the visual label set** from 40 to 200+ negatives, with a second
   reviewer. The 40-row AUC is promising but small.
3. **Fit the height profile**, not the depth prior. Replace the Gaussian width
   estimate with a radial profile fit; target <300 m.
4. **Add IHO DCDB/CSB coverage** to the feed (done) and keep the catalog gate
   ahead of confidence; it is the strongest single filter.
5. **Do not tune morphology further** without the larger label set.
