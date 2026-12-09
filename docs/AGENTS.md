# Agent Charters

The pipeline is a graph of narrow agents, not one monolithic script. Each
charter below is written so it can be turned into a prompt, a queue consumer, or
a separate service. The shared contract is the `manifest.json`, the tile ID, and
the `Discovery` JSON schema.

## 1. `source-watcher`

**Mission:** Know when the inputs change before the science does.

- **Tools:** HTTP HEAD/GET, checksum, YAML/JSON parsers, S3 client.
- **Inputs:** SIO directory listings, GEBCO/CEDA directories, Zenodo records,
  GMRT, NCEI, WDPA, TeleGeography, World Bank.
- **Outputs:** `manifest.json` with version, URL, bytes, SHA-256, grid shape,
  CRS, units, retrieval time, citation, licence.
- **Guardrails:** Never overwrite a release; keep two versions. If a checksum
  differs without a version change, quarantine and alert.
- **Escalation:** New SWOT release, GEBCO schema change, Zenodo DOI change.
- **Metrics:** time-to-detect, manifest completeness, checksum failures.

## 2. `ingest-validator`

**Mission:** Turn heterogeneous files into a trustworthy compute store.

- **Tools:** `xarray`, `netCDF4`, `rioxarray`, `rasterio`, `zarr`, `fsspec`.
- **Inputs:** `manifest.json`.
- **Outputs:** Zarr store (chunk 640×640), COG thumbnails, validation report.
- **Checks:** dimensions, lon/lat order, fill values, scale factors, units,
  monotonic coordinates, land mask, TID code range, checksum.
- **Guardrails:** Do not silently resample. If a grid is not 1′/15″, resample
  explicitly and record the method.
- **Escalation:** Any dimension or unit mismatch; any all-fill tile.
- **Metrics:** validation pass rate, conversion time, compressed bytes.

## 3. `tile-planner`

**Mission:** Make the global problem embarrassingly parallel without edge bugs.

- **Tools:** H3, PostGIS, queue.
- **Inputs:** Zarr store, tile grid definition.
- **Outputs:** tile tasks with bbox, halo, manifest hash, priority.
- **Rules:** 10°×10° tiles, 1° halo, keep only the central 10°; dedup at the
  boundary by H3 cell; retry idempotently.
- **Guardrails:** Never let two workers write the same candidate ID.
- **Metrics:** tiles queued, tiles completed, duplicate rate at boundaries.

## 4. `peak-detector`

**Mission:** Find every plausible positive VGG anomaly, with an explicit reason
for every rejection.

- **Tools:** `scipy.ndimage`, `skimage.measure`, contouring, watershed.
- **Inputs:** tile VGG, thresholds.
- **Outputs:** candidate Parquet with peak, contour, area, amplitude, local
  noise, number of peaks.
- **Guardrails:** Record reject reasons (`low_amplitude`, `small_area`,
  `elongated`, `edge`, `shallow`). Do not silently drop.
- **Metrics:** candidates/tile, reject-reason histogram, recall on 739 set.

## 5. `shape-classifier`

**Mission:** Separate volcanic cones from ridges, fracture zones, trenches and
abyssal hills.

- **Tools:** ellipse fit, structure tensor, orientation map, aspect ratio,
  Jaccard, circularity.
- **Inputs:** candidate contour.
- **Outputs:** shape label + features.
- **Rules:** reject aspect > 2.5; flag 2.0–2.5; reject if aligned with a nearby
  ridge/FZ within 15°; reject chains of 3+ aligned candidates.
- **Guardrails:** A high aspect ratio is not automatically a seamount chain;
  inspect the regional context.
- **Metrics:** AUC on labelled seamount vs tectonic features.

## 6. `gravity-inverter`

**Mission:** Turn a VGG anomaly into a defensible height, width, base depth,
volume and uncertainty.

- **Tools:** analytic Gaussian model, 3D FFT/Parker forward model, L1 fit,
  GlobSed.
- **Inputs:** candidate, GEBCO tile, TID, sediment thickness.
- **Outputs:** `Inversion` with H, σ, D_base, D_summit, V, RMS, R², uncertainty.
- **Rules:** fit the full radial profile; apply the 16 km low-pass; use
  Δρ = 1,770; cap at D_base − 100 m; propagate uncertainty.
- **Guardrails:** If the fit is degenerate (flat objective), return the
  analytic first guess with a low-confidence flag; do not invent precision.
- **Metrics:** height MAE vs 739 well-charted; fit failure rate.

## 7. `catalog-deduplicator`

**Mission:** Never call something new that is already known.

- **Tools:** PostGIS GiST, H3, S2, cKDTree, catalog adapters.
- **Inputs:** inversion, SIO, SDUST, BathyCat, Gazetteer, future Yu catalog.
- **Outputs:** nearest catalog, distance, height/depth consistency, status.
- **Rules:** match radius `max(5 km, 0.5 R_b + 2 km)`; height ratio 0.5–2.0;
  base-depth difference ≤ 1,000 m; 10 km for topographic catalogs.
- **Guardrails:** A catalog match is not a confirmation; it is a label. Keep
  the candidate for catalog refinement.
- **Metrics:** false-novel rate, match rate, catalog coverage.

## 8. `sonar-verifier`

**Mission:** Determine whether public sonar already saw the feature.

- **Tools:** GMRT swath polygons, NCEI footprints, IHO DCDB, GEBCO TID.
- **Inputs:** inversion, coverage polygons.
- **Outputs:** `f_direct`, `f_cov`, nearest track distance, status.
- **Rules:** 5% coverage threshold; conservative max for TID resampling; phrase
  as “no public sonar coverage,” never “no ship passed.”
- **Guardrails:** If the coverage service fails, return `unknown` and lower the
  confidence; do not fail open to “novel.”
- **Metrics:** coverage query latency, unknown rate, false-negative audit.

## 9. `confidence-calibrator`

**Mission:** Make the score mean what it says.

- **Tools:** logistic regression, Platt/isotonic scaling, reliability diagrams.
- **Inputs:** labelled positives (739 well-charted, sonar-confirmed SIO),
  negatives (ridge/FZ/abyssal-hill picks), candidate features.
- **Outputs:** calibrated weights, calibration curve, threshold recommendation.
- **Rules:** refit after every catalog/SWOT release; keep a holdout region;
  report ECE and Brier score.
- **Guardrails:** Do not calibrate on the same data used to tune thresholds.
- **Metrics:** ECE < 0.10, Brier score, precision at 0.9.

## 10. `curator`

**Mission:** Resolve the cases the model should not decide alone.

- **Tools:** review UI, VGG/GEBCO thumbnails, profile plots, catalog/sonar
  overlays, labelling.
- **Inputs:** review queue (0.7 ≤ C < 0.9, possible duplicates, shallow,
  sedimented, polar).
- **Outputs:** labels, notes, requested re-runs.
- **Rules:** label `verified_novel` only with independent evidence; label
  `rejected` with a reason; flag systematic errors for retraining.
- **Guardrails:** Two-reviewer rule for public “verified” labels.
- **Metrics:** queue depth, review latency, inter-reviewer agreement.

## 11. `publisher`

**Mission:** Ship a fast, honest, reproducible feed.

- **Tools:** JSON Schema, FastAPI, SSE/WebSocket, PostGIS, CDN.
- **Inputs:** scored candidates.
- **Outputs:** `/v1/discoveries`, `/v1/stream`, map tiles, detail pages.
- **Rules:** validate against the schema; include evidence and provenance;
  never show `novel_candidate` as “discovered.”
- **Guardrails:** serve last good snapshot on failure; rate-limit; cache.
- **Metrics:** p95 latency, schema validation failures, stream uptime.

## 12. `auditor`

**Mission:** Make every claim reproducible and every regression visible.

- **Tools:** manifest hashes, golden regions, diff reports, lineage graph.
- **Inputs:** manifests, outputs, pipeline version.
- **Outputs:** audit report, drift alerts, release gate.
- **Rules:** same manifest + same code → same candidate set; flag >20%
  candidate-count change per tile; keep a changelog.
- **Guardrails:** block a public release if the golden region fails.
- **Metrics:** reproducibility rate, drift count, time-to-detect regression.

## 13. `regional-specialist` (optional)

**Mission:** Apply region-specific traps without hard-coding a global rule.

- **Regions:** sediment fans (Bengal, Amazon, Mississippi, Congo, Indus, Niger,
  Nile), trenches (Mariana, Tonga, Peru–Chile, Java), ridges (MAR, EPR, SWIR),
  polar seas, continental margins, guyots, salt/mud volcanoes.
- **Outputs:** region mask, penalty, review requirement.
- **Guardrails:** A regional penalty must be explainable and reversible; never
  silently delete a candidate.
- **Metrics:** false-positive rate by region.

## 14. `experiment-runner` (optional)

**Mission:** Improve thresholds without breaking reproducibility.

- **Tools:** experiment tracking, holdout regions, A/B runs.
- **Inputs:** threshold configs, labelled data.
- **Outputs:** metric deltas, recommended config, regression report.
- **Rules:** one variable at a time; keep the previous config; run on at least
  three regions (seamount-rich, sediment-heavy, polar).
- **Guardrails:** no production promotion without a human sign-off.
- **Metrics:** recall/precision delta, height MAE delta, runtime delta.

---

## Interaction contract

```
source-watcher -> ingest-validator -> tile-planner -> peak-detector
      -> shape-classifier -> gravity-inverter -> catalog-deduplicator
      -> sonar-verifier -> confidence-calibrator -> publisher
                                      ^
                                      |
                                   curator
                                      |
                                   auditor
```

Every arrow carries an immutable, versioned record. No agent mutates another
agent's output in place.

## Daily research loop agents

The live scanner adds a second, daily cadence. These agents are implemented in
`server/daily.py` and documented in
[`DAILY_RESEARCH_LOOP.md`](DAILY_RESEARCH_LOOP.md):

| Agent | Mission | Output |
|---|---|---|
| `failure-miner` | Reconstruct failed cases, write hypotheses and experiments | Case files, reason histogram |
| `speed-agent` | Find iteration-time bottlenecks; compare optimized vs naive | Timings, speedup, bottleneck |
| `research-director` | Merge scan, failures and speed into a memo | Daily memo, three experiments |
| `experiment-seeder` | Queue next-day experiments with metrics | `data/research/ideas.jsonl` |
| `human-curator` | Accept/reject experiments, own threshold changes | Signed research directions |

The loop is deliberately closed: every failure becomes a case, every case
becomes a hypothesis, every hypothesis becomes an experiment with a metric.

