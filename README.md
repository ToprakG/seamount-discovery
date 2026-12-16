# Seamount Discovery

This project is an open pipeline. It finds seamount candidates in satellite
gravity data. Each candidate moves through shape filters, a gravity inversion,
catalog checks, and sonar checks. Every rejection keeps a reason.

**Status:** we stopped the scanner. **No candidate is an expert-confirmed
discovery.**

**v1.0.0 headline:** 37,450 gravity candidates → 222 credible → 36 sonar-backed
review candidates → 30 pass the radius-aware rule → **15 independently
replicated by a second survey** → 0 expert-confirmed.

**Cite and licence:** use [`CITATION.cff`](CITATION.cff). Code is MIT; derived
data are CC BY 4.0 ([`DATA_LICENSE.md`](DATA_LICENSE.md)). No DOI yet.
Repository: <https://github.com/ToprakG/seamount-discovery>. Release notes:
[`RELEASE_NOTES.md`](RELEASE_NOTES.md).

## What you can claim

| Safe claim | Unsafe claim |
|---|---|
| The pipeline processed 37,450 gravity candidates. | “2,828 verified seamounts” |
| 36 candidates have sonar evidence; 15 are independently replicated by a second survey. | “35 discoveries” |
| A random audit implies about 48 directly verifiable candidates (range 36–62). | “99% confirmation” |

## Results at the final pass

Pass date: 2026-12-06/07.

| Stage | Count |
|---|---:|
| Raw gravity candidates | 37,450 |
| Catalog-known | 24,074 |
| Sonar-checked | 3,934 |
| Tier A / B / C | 132 / 3,777 / 9,467 |
| Strict finalists | 15 |
| Credible pool | 222 |
| Sonar-backed review set | 36 |
| Pass radius-aware rule | 30 |
| Independently replicated (MGDS) | 15 |
| Expert-confirmed discoveries | 0 |

The tiers rank evidence strength. Tier A holds the strictest, context-clean
candidates. Tier C holds weak or incomplete evidence.

The review set of 36 has five parts:

| Source | Count |
|---|---:|
| Strict finalists | 15 |
| Audit survivors | 5 |
| EMODnet measurement | 1 |
| MB-System batch | 11 |
| GA / NIWA sampling | 4 |

Of the 30 candidates that pass the radius rule, **15 are independently
replicated** by a second MGDS survey, 3 have an MGDS conflict (the independent
survey rejects the candidate), 4 have no MGDS data, and 8 have no MGDS file
within 20 km. The packet carries an `independent` flag and the MGDS fields.

Rebuild the packet with provenance:

```bash
PYTHONPATH=src .venv/bin/python -m server.build_review_packet
```

It writes `data/candidates/review_packet.csv`, `review_packet.json`, and a
SHA-256 manifest for every input.

## How the pipeline works

1. Read a 5° SWOT gravity tile.
2. Compute the VGG (vertical gravity gradient). Detect closed positive anomalies
   above 12 E (Eötvös).
3. Reject shapes that are too small, too long, or clipped at the tile edge.
4. Fit a Gaussian edifice. Invert the height from the anomaly.
5. Correct the height for sediment cover. Use GlobSed for the sediment
   estimate.
6. Match the candidate against the SIO and KW catalogs.
7. Check public sonar archives for a track over the candidate.
8. Score the confidence. Publish the evidence.

Each step writes a reason for each rejection. No step deletes a candidate
without a record. The graph is in
[`pipeline/architecture.mmd`](pipeline/architecture.mmd).

## Quick start

1. Create the environment.

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

2. Run the 36 unit tests.

   ```bash
   PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
   ```

3. Start the live console.

   ```bash
   .venv/bin/uvicorn server.app:app --host 0.0.0.0 --port 8000
   ```

4. Open `http://localhost:8000`.

The console connects to `/v1/stream`. The top-right pill shows **LIVE** while
the stream is open. It shows **SIM** when the browser uses local simulation.

If `data/curv_SWOT_06.nc` exists, the scanner reads real VGG tiles and the mode
becomes **REAL VGG**. Without this file, the scanner runs a synthetic digital
twin.

## API endpoints

| Endpoint | Purpose |
|---|---|
| `/v1/stream` | SSE: metrics, sector, discovery |
| `/v1/map/layers` | Globe layers: 15 verified / 222 credible / 9,442 unmapped |
| `/v1/audit` | Audit precision and coverage-conditioned projection |
| `/v1/tier-a` | 132 Tier A review points, with 10 A finalists flagged |
| `/v1/metrics` | Current scan snapshot, including `shadow` counters |
| `/v1/filters` | Filter funnel, active profile, shadow A/B |
| `/v1/discoveries` | Last 100 discoveries |
| `/v1/verify` | Verification probe: TID, GMRT, NCEI, DCDB, CSB |
| `/v1/stats` | Reconciled counts by status |
| `/v1/review` | Priority review queue |
| `/v1/export/reconciled.csv` | Flat export |
| `/v1/export/reconciled.geojson` | GeoJSON export |
| `/v1/research/latest` | Structured daily research memo |
| `POST /v1/research/run` | Force a fresh memo |
| `/v1/research/memo` | Full Markdown memo |
| `/health` | Mode, tiles, candidates |

## Globe layers

The home page runs in `PIPELINE_MODE`. It does not use the scanner or the
stream. The globe has three layers and one replay control.

| Layer | Colour | Count | Meaning |
|---|---|---:|---|
| Verified 15 | Gold `#FFB800` | 15 | Strict, context-clean multibeam finalists |
| Credible Pool | Cyan `#00F0FF` | 222 | 132 Tier A plus 90 credible B+ |
| Unmapped Pool | Slate | 9,442 | Non-sonar, catalog-clear gravity candidates |
| Simulate Live Scan | Cyan | 15 | Animated 5° × 5° box over the finalists |

Click a point to open the detail panel.

## Global ocean screen

The first pass screened all 9,442 non-sonar rows with four masks: VGG_34 (a VGG
model), GlobSed, plate boundary, and EMAG2v3 (a magnetic anomaly grid).

| Result | Count |
|---|---:|
| Land rows | 7,741 |
| Ocean rows | 1,701 |
| Strict ocean targets | 33 |

The 100-row broad file includes 16 shallow or coastal cells. Use
[`data/candidates/unmapped_targets_strict.csv`](data/candidates/unmapped_targets_strict.csv)
for the strict set.

A claim of 1,000–3,000 targets is impossible inside a 1,701-candidate ocean
pool. The 33 strict targets are geophysical. They are not sonar-verified.

## Random audit

The sonar-subset precision is not a global rate. We re-ran the audit on the
ocean pool only, because 83% of the original 9,442-row pool is land.

Design: 1,500 samples from 1,701 ocean candidates, grouped by basin and
latitude. Each sample gets a direct NCEI multibeam patch. There is no GMRT
fallback.

| Metric | Result |
|---|---:|
| Direct NCEI measurements | 264 / 1,500 (17.6%) |
| Legacy rule, confirmed | 54 |
| Legacy precision | 20.5% (95% CI 16.0–25.7) |
| Radius-aware rule, confirmed | 42 |
| Radius-aware precision | 15.9% (95% CI 12.0–20.8) |
| Expected directly verifiable | ~48 (range 36–62) |

The radius-aware rule allows `max(2 km, 3.6·H) + 2.6 km` of peak offset. The
2.6 km term is one detection kernel. The literal geometric rule alone rejects
real edifices and gives 8.0%.

The old 2,828 projection assumed sonar coverage where none exists. The earlier
~89 estimate used a land-diluted denominator and a permissive 8.9 km offset
rule. Both are superseded.

## Regional sonar archives

The project implements six regional adapters: EMODnet, JAMSTEC DARWIN, USGS
CMGP, NIWA, Geoscience Australia, and GNS.

Across 222 credible candidates, the adapters found:

| Source | Hits |
|---|---:|
| EMODnet | 4 |
| JAMSTEC tracklines | 55 |
| NIWA swath | 1 |
| GA depths | 12 |
| USGS | 0 (no US candidates) |

68 candidates have at least one sonar-archive hit. Finalist
`sm-672e6f6de179` has a JAMSTEC trackline 1.0 km away.

The four EMODnet grids gave one sonar edifice: `sm-cc1e6544d5b3`, 1,023 m
relief, 2.5 km offset. It has about 2,994 m of GlobSed cover. Treat it as an
expert-review candidate, not a finalist.

JAMSTEC blocks access to raw MBES data. The host `192.244.228.101` rejects
connections on ports 21, 22, 80, and 443. NCEI has no 2013 YOKOSUKA survey.

## MB-System batch

MB-System processed 102 high-value Tier-B track leads.

| Result | Count |
|---|---:|
| Sonar-confirmed shapes | 29 |
| Catalog-clean and low-sediment | 11 |

A 2026-12-10 retry fixed two batch bugs: MB-System could not read gzip files,
and format detection accepted garbage coordinates. The retry and later passes
recovered nine confirmations; one (`sm-4a389fce62cb`) passes every context test
and joins the review set. The frozen CSV stays at 35; the addition is in
`data/candidates/review_additions_2026-12-10.csv`.

A catalog-clean candidate has no catalog match. A low-sediment candidate has
less than 200 m of sediment cover.

GA and NIWA sampling gives 4 more candidates. The batch does not confirm a
discovery. It moves a candidate to expert review.

## Repository map

| Path | Purpose |
|---|---|
| `src/seamount_pipeline/` | Reference core: detector, filters, gravity, score |
| `server/` | Scanner, API, audits, MB-System, regional adapters |
| `frontend/` | Live console and home globe |
| `config/` | Dataset manifest, thresholds, agent roster |
| `schemas/` | JSON Schema and sample payload |
| `tests/` | 36 unit tests |
| `docs/` | Specification, methods, and results |
| `data/` | Inputs, grids, candidates, and exports |

<details>
<summary>Main files</summary>

```
docs/SPECIFICATION.md              Full engineering specification
docs/AGENTS.md                     Agent charters and interaction contract
docs/LIVE_SCANNER.md               Live backend and SSE run guide
docs/DAILY_RESEARCH_LOOP.md        Daily failure, speed, and experiment loop
docs/FALSE_POSITIVE_FILTERING.md   Literature review, decision tree, thresholds
docs/CALIBRATION.md                First ablation results
docs/EXPERIMENTS.md                Gate ablation, threshold sweep, calibration
docs/LABELING.md                   Review queue and label scoring
docs/GLOBAL_GEOPHYSICS.md          Four-mask screen and 33 strict targets
docs/VIDEO.md                      Blender dive and 20 s data animatic
docs/SONAR_VERIFICATION.md         Catalog and sonar verification results
docs/NON_SONAR_EVIDENCE.md         TID, DEM, and magnetic evidence ladder
docs/RAW_ARCHIVE.md                NCEI raw survey mining
docs/PIPELINE.md                   Cohort runner, SQLite state, dashboard
docs/REVIEW_PACKET.md              Tier-A shape audit and shortlist
docs/EXPANDED_REVIEW.md            Widened B+ review and source probes
docs/STATISTICAL_VERIFICATION.md   Precision and cross-grid checks
docs/RANDOM_AUDIT.md               Random audit and B census
docs/REGIONAL_ARCHIVES.md          Regional archive results
docs/FINAL_STATUS.md               Final state, audit, blockers
docs/NEXT_STEPS.md                 Research strategy and prioritized roadmap
docs/RESEARCH_LOG.md               Experiments, results, and negative findings
docs/TRANSIT_PROPOSAL.md           Ship / USV transit ask for the 30 pass candidates
docs/ARCHIVE_NAV_STATUS.md         R2R navigation manifest and swath-archive status
docs/OUTREACH.md                   Transit outreach drafts and program contacts
docs/MB_SYSTEM.md                  MB-System install and 102-lead batch
frontend/index.html                Single-file live console
frontend/video.html                Deterministic WebGL animatic
server/app.py                      FastAPI app: UI, SSE, research API
server/pipeline.py                 Cohort runner, tiers, sonar pass
server/scanner.py                  5° tile scan engine
server/catalog.py                  SIO/KW catalog index
server/random_audit.py             Random stratified audit
server/audit_b.py                  Tier-B census
server/audit_combine.py            Combined audit summary
server/audit_ocean_domain.py       Ocean-domain audit correction
server/audit_ocean_1500.py         Ocean-only audit, 1,500 samples
server/rescore_offset.py           Radius-aware confirmation re-score
server/rescore_review.py           Review-set re-score
server/build_raw_queue.py          Dedup + mosaic-first raw queue
server/mb_targeted.py              Probe-then-target pull for large surveys
server/build_review_packet.py      Uniform 36-row packet + manifest
server/sonar_fit.py                Radial / matched-filter measurement test
server/validate_fit.py             Fit validation on 264 audit patches
server/ranker_experiment.py        Hand score vs logistic ranker
server/sonar_recenter.py           Sonar-first recovery test (rejected)
server/mb_mosaic_pass.py           Mosaic-covered queue pass
server/r2r_nav_manifest.py         R2R navigation manifest for targeted rows
server/r2r_nav.py                  R2R GeoCSV nav -> per-file positions
server/mgds_adapter.py             MGDS FileServer per-file swath adapter
server/mgds_measure.py             MGDS download + MB-System measurement
server/regional_archives.py        Regional archive adapters
server/regional_probe.py           Regional batch runner
server/regional_measure.py         EMODnet grid measurement
server/global_geophysics.py        Four-mask global screen
server/mb_process.py               Raw survey processing
server/mb_batch.py                 Resumable MB-System batch
server/blender_sm00f.py            Blender dive scene
server/blender_overlays.py         Typography overlays
server/blender_audio.py            Drone and ping audio bed
server/daily.py                    Daily agent loop
server/state.py                    Shared state and event bus
server/reconcile.py                Batch dedup and verification
server/ocean_scan.py               Ocean-only candidate screen
server/sonar_confirm.py            NCEI sonar patch measurement
server/render_video.py             Frame renderer for the 20 s animatic
server/run.sh                      Server start script
frontend/README.md                 Frontend run guide and SSE contract
config/datasets.yaml               Dataset manifest
config/thresholds.yaml             Detection and inversion constants
config/agents.yaml                 Agent roster
schemas/discovery.schema.json      Public payload schema
schemas/example.json               Valid sample payload
pipeline/architecture.mmd          Mermaid architecture diagram
```

</details>

## Defaults

| Parameter | Value |
|---|---|
| VGG threshold | 12 E (about 3σ of the 3.6–3.7 E background) |
| Smoothing | Gaussian σ = 1.4′ |
| Minimum contour area | 30 km² (sub-km mode), 50 km² (standard) |
| Aspect ratio | ≤ 2.0; reject above 2.5 |
| Density contrast | 1,770 kg m⁻³ (2,800 − 1,030) |
| σ/H | 2.4 |
| Low-pass filter | 16 km |
| Height range | 450–3,000 m |

## Limits

- Gravity is not proof. A `novel_candidate` becomes `verified_novel` only after
  independent sonar data or expert review.
- “No public sonar coverage” does not prove that no ship passed the site.
- The 9,442 pool is 82% land. Use the ocean pool of 1,701 for any global claim.
- The 33 strict targets are geophysical. They are not sonar-verified.
- JAMSTEC blocks raw MBES access. 131 MB-System leads remain, mostly large
  surveys.
- No public URL or DOI exists for this project yet.
- TeleGeography cables (CC BY-NC-SA 3.0), WDPA (no commercial use), and
  BathyCat (CC BY-NC-ND 4.0) have licence limits.
- You cannot reproduce a discovery without a manifest hash. Pin every input
  version.
- Raw inputs and grids are not in git. Load them from the manifest in
  `config/datasets.yaml` before a full run.

## Terms

| Term | Meaning |
|---|---|
| VGG | Vertical gravity gradient. A seamount shows as a positive anomaly. |
| Eötvös (E) | The unit of VGG. One E is 10⁻⁹ s⁻². |
| GlobSed | A global model of sediment thickness. |
| GEBCO TID | The GEBCO source identifier for each bathymetry cell. |
| MBES | Multibeam echosounder. A sonar system that maps a swath of seafloor. |
| MB-System | Open-source software that processes MBES data. |
| NCEI | US National Centers for Environmental Information. |
| GMRT | Global Multi-Resolution Topography. |
| DCDB | IHO Data Centre for Digital Bathymetry. |
| CSB | Crowdsourced bathymetry. |
| SIO/KW | Open seamount catalogs used for novelty checks. |
| EMODnet | European Marine Observation and Data Network. |

## Documentation

Start with these three documents:

| Document | Content |
|---|---|
| [`docs/FINAL_STATUS.md`](docs/FINAL_STATUS.md) | Final state, audit, regional results, blockers |
| [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md) | Datasets, algorithms, storage, architecture |
| [`docs/RANDOM_AUDIT.md`](docs/RANDOM_AUDIT.md) | Audit design, results, and survivors |

For a specific topic, use the main file list above. Each document states its data
sources and its limits.

## Earlier runs

An incremental reconcile on 2026-12-05 found 5,785 unique features and 3,903
novel features. The full-ocean pass replaced these numbers. For live counts,
call `/v1/stats`.
