# Research Log — 2026-12-10

Four experiments were run to advance the verification science. Two produced
usable numbers; two are negative results that prevent false claims.

## 1. Ocean-only audit — accepted

Design: 1,500 random samples from the 1,701-candidate ocean pool, stratified by
basin and 30° latitude band, direct NCEI multibeam only.

| Rule | Confirmed | Precision | 95% CI |
|---|---:|---:|---|
| Legacy (8.9 km offset) | 54/264 | 20.5% | 16.0–25.7 |
| Radius, literal | 21/264 | 8.0% | 5.3–11.9 |
| Radius + 2.6 km kernel | 42/264 | **15.9%** | 12.0–20.8 |

Coverage is 17.6% (264/1,500). Expected directly verifiable candidates: ~48
(range 36–62). The literal rule is too strict; the kernel term is one detection
kernel and is the defensible choice.

Files: `audit_ocean_1500.csv/.json`, `server/audit_ocean_1500.py`.

## 2. Radial fit — negative for individual claims

Question: does a plane + Gaussian fit beat the legacy median-ring/max-min
measurement?

Result on the same 264 patches: fit precision 40/264 = 15.2% (CI 11.3–20.0),
statistically indistinguishable from the legacy 15.9%. But per-candidate
stability is poor: relief difference median +10 m, p10 −425 m, p90 **+3,610 m**;
offset difference p90 ±7 km.

A plane-detrended matched filter was also tested. It is biased low (427 m vs
1,313 m on the SOJN04 edifice) because the outer-ring plane absorbs the broad
base.

Decision: keep the legacy estimator for the aggregate rate. Do not use either
fit for individual discovery claims without a better base-level model.

Files: `server/sonar_fit.py`, `server/validate_fit.py`, `audit_fit.csv`.

## 3. Calibrated ranker — negative

Question: can a multi-physics logistic model beat the pipeline's hand score?

Training: 714 sonar-measured candidates (152 confirmed, 561 rejected), spatial
5-fold CV by tile. External test: the independent 264-candidate audit.

| Model | CV AUC | External AUC | Precision@42 |
|---|---:|---:|---:|
| Hand score | — | **0.685** | **26.2%** |
| Logistic ranker | 0.609 | 0.543 | 19.1% |

The ranker is worse and miscalibrated (all audit predictions >0.8, observed
15.9%). The hand score already captures most of the signal; the missing variable
is sonar coverage, not candidate ranking.

Decision: do not replace the score. If a ranker is revisited, add coverage as a
feature and train on the random audit, not the coverage-selected sonar set.

Files: `server/ranker_experiment.py`, `ranker_scores.csv`, `ranker_report.json`.

## 4. Sonar-first recovery — rejected by visual QC

Question: 44 mosaic-covered queue rows were rejected because the sonar peak was
8–23 km from the gravity pick. Several had >1,000 m of relief. Are they hidden
edifices?

Recentering on the sonar peak and re-running catalog/sediment/plate/name checks
produced 11 “clean” candidates, including three above 2,000 m relief. That
looked like a major gain.

Visual inspection of the patches killed it. The examples are swath strips with
no-data edges and along-track striping, not cones. The high relief comes from
the swath edge, and the half-relief contour follows the strip. Edge and
local-coverage tests were added to the script; the visual check already shows
the failure mode.

Decision: no candidate is promoted. The 44 rows are mismatches, not hidden
seamounts. Any future recentering must require:

- peak at least 5 km from the patch edge,
- ≥80% valid soundings within 5 km of the peak,
- a half-relief contour that does not touch the patch border,
- a single component with aspect ≤2.5 and fill ≥0.4,
- a visual check before promotion.

Files: `server/sonar_recenter.py`; the draft output was discarded.

## 5. MB-System repair — accepted

Two bugs fixed: gzip files were passed to MB-System, and format detection
accepted garbage coordinates. The batch went from 20 to 29 confirmed shapes;
49 remain no-data, mostly coverage gaps. One new candidate passes every context
test (`sm-4a389fce62cb`) and joins the review set.

The rebuilt queue removes 61 already-confirmed and 70 processed rows, measures
44 from the NCEI mosaic, and flags 173 large surveys for targeted pulls. All 44
mosaic leftovers were rejected shapes; no new confirmations.

Files: `server/mb_batch.py`, `build_raw_queue.py`, `mb_mosaic_pass.py`,
`raw_queue_v2.csv`.

## 6. MGDS independent replication — accepted (2026-12-16)

The MGDS FileServer exposes per-file MBSystem records with start/stop
coordinates. A full pass over the 22 passing candidates with an MGDS file
within 20 km measured the nearest usable file for each:

- **15 independently confirmed** by a second survey
- **3 conflicts** (the MGDS file rejects the candidate on offset)
- **4 no data** (3 format/coverage failures, 1 stalled download)

| Feature | MGDS survey | MGDS relief / offset | NCEI relief / offset |
|---|---|---|---:|
| `sm-00f7478069cd` | GLOR04MV | 1,051 m / 3.6 km | 1,313 m / 4.3 km |
| `sm-2de073b73e80` | AT37-05 | 1,179 m / 0.1 km | 1,112 m / 0.2 km |
| `sm-0df69a98b3be` | CNTL14RR | 876 m / 1.5 km | 846 m / 1.8 km |
| `sm-1838f395fdd6` | MGL1602 | 888 m / 3.9 km | 804 m / 3.8 km |
| `sm-5256dedbc775` | WEST01MV | 960 m / 1.4 km | 826 m / 1.6 km |
| `sm-ebb67ebd2637` | MGL0808 | 804 m / 1.4 km | 774 m / 1.4 km |
| `sm-16c692cc9006` | EW9709 | 787 m / 0.9 km | 820 m / 0.7 km |
| `sm-672e6f6de179` | WEST13MV | 777 m / 1.3 km | 818 m / 1.3 km |
| `sm-1c453f5506c3` | SO201-1b | 696 m / 2.2 km | 772 m / 2.6 km |
| `sm-5d1bf660187c` | MGLN07MV | 675 m / 2.3 km | 634 m / 2.0 km |
| `sm-4a389fce62cb` | KN172-17 | 635 m / 0.2 km | 608 m / 0.3 km |
| `sm-fb599d0b07f0` | TN320 | 594 m / 2.5 km | 903 m / 3.1 km |
| `sm-70ecc35d9d68` | GENE03RR | 474 m / 2.7 km | 523 m / 2.6 km |
| `sm-4f96f9803749` | MV1105 | 467 m / 3.8 km | 403 m / 4.5 km |
| `sm-d450c5742d57` | NBP0406 | 436 m / 1.4 km | 381 m / 3.3 km |

All 15 confirm an edifice at the candidate with relief ≥ 436 m; offsets agree
within 2 km. Relief differs by up to ~35% between surveys, which is expected
given different swath coverage and base levels.

Conflicts: `sm-d684b7f4842f` (DANA01RR), `sm-204d91f48d23` (NECR02RR),
`sm-0fba3de1c34f` (NBP0304C) — the MGDS peak is 12–15 km off and the candidate
is flagged `conflict` in the packet. No data: `sm-a06faa6692ee`,
`sm-c80353c11a5b`, `sm-cb9d84b7f921`, `sm-10dff36a221f`.

The packet now carries `mgds_status`, `mgds_survey`, `mgds_relief_m`,
`mgds_offset_km`, `independent`, and `mgds_flag` (`replicated`, `conflict`,
`no_data`, `untested`). Of the 30 pass candidates: 15 replicated, 3 conflict,
4 no data, 8 untested. The adapter also covers 154 of the 173 targeted rows
(114 within 20 km), and R2R navigation maps raw files to positions for the 74
targeted rows with R2R nav products.

Files: `server/mgds_adapter.py`, `server/mgds_measure.py`,
`mgds_measurements.csv`, `mgds_targeted_coverage.csv`,
`review_packet.csv`.


## Bottom line

The binding constraint is sonar coverage, not detection or ranking. With direct
coverage on 17.6% of the ocean pool, the defensible expectation is ~48
verifiable candidates. The review set is 36 (30 pass the radius rule, 6
reject). **15 of the 30 are independently replicated** by MGDS surveys; 3 carry
an MGDS conflict. No expert-confirmed discovery is justified yet.

The most valuable next step is not another model. It is more independent sonar:
a targeted pull with per-file navigation, or a ship/USV transit over the top
targets.
