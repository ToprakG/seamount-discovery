# Labeling the Residual Candidates

The positive side is covered by the SIO/KW catalog: **16,734 charted entries**
(sonar within 2 km), of which **15,348** are 450–2,500 m tall. The 739-file
`smtdata_739.xlsx` is the Gevorgian et al. (2023) analysis set; it is only on
Zenodo, which returns HTTP 403 in this environment, and it is not on the SIO
HTTP tree.

The unresolved side is **negative labels**. The province experiment gives an
upper bound, not ground truth: a circular detection on the Mid-Atlantic Ridge
may be a real, uncatalogued seamount.

## Export the queue

```bash
PYTHONPATH=src .venv/bin/python -m server.labels --export
```

Writes `data/labels/review_queue.csv`:

| column | meaning |
|---|---|
| `feature_id` | stable ID (`sm-…`) |
| `source` | `negative` (residual novel province candidate) or `positive` |
| `label` | **blank** for the queue; fill `1` = seamount, `0` = false positive |
| `province` | expected-negative province or `charted` |
| `confidence` | refit logistic score (not the live hand score) |
| `r2`, `center_fraction`, `aspect`, `coherence`, `circularity`, `area_km2`, `snr` | measured filter metrics |
| `sonar_fraction`, `tid_direct`, `verification_status` | current coverage evidence |
| `notes` | free text |

The current queue has **105 residual novel candidates** from 21 provinces.
Label them with the VGG tile, the GMRT/NCEI/DCDB coverage, and any catalog
context. Do not use the model score to decide the label.

## Review result (2026-12-05)

The 105 rows were reviewed against SIO/KW proximity and VGG patch morphology:

| Label source | Count | Decision |
|---|---:|---|
| catalog | 65 | within 15 km of an SIO/KW entry with height ratio 0.5–2.0 → `1` |
| visual | 40 | no catalog match; linear/broad/multi-lobe patch → `0` |

This exposed a sampler bug: the province experiment excluded catalog entries
within 20 km of the **tile centre**, not the candidate. The scanner's catalog
gate removes 65 of the 105, so they should never have been counted as novel
false positives. The corrected gate FP rate is **45.7%**, not 74%.

Evaluating the retrained score on 75 charted positives vs the 40 visual
negatives:

| Metric | Result |
|---|---:|
| AUC | **0.800** |
| Brier | 0.227 |
| ECE | 0.222 |
| Precision @0.35 | 0.845 (recall 0.653) |
| Precision @0.50 | **0.947** (recall 0.480) |
| Precision @0.60 | **0.971** (recall 0.440) |

`server.label_review` regenerates the evidence table and the contact sheets in
`data/labels/sheets/`; `server.label_eval` reproduces the metrics. The 40
negatives are a starting point, not a definitive benchmark.


## Score the labels

```bash
PYTHONPATH=src .venv/bin/python -m server.labels --score data/labels/review_queue.csv
PYTHONPATH=src .venv/bin/python -m server.label_eval
```

`labels --score` reports the queue's catalog/visual mix and its AUC; because the
65 catalog rows are known seamounts, that AUC is **not** the discovery
benchmark. `label_eval` is the model benchmark: 75 charted positives vs the 40
visual negatives. Re-run `server.experiments` after adding labels so the
province tiles and the review queue stay aligned.

## Rules

- Label by morphology and context, not by whether the candidate is convenient.
- A ridge-flank cone can be a real seamount; mark it `1` if the edifice is
  plausible and the linear-fabric evidence is weak.
- A sediment-fan bump with no relief and no sonar is usually `0`.
- Keep the `notes` column specific; it is the audit trail.
