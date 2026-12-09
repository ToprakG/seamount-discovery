# Seamount Pipeline

One resumable state machine over the candidate queue, with a live dashboard.
This is the orchestration layer over the existing detector, catalog, TID, DEM,
magnetic and sonar modules.

## Run

```bash
# one-time
PYTHONPATH=src .venv/bin/python -m server.pipeline init
PYTHONPATH=src .venv/bin/python -m server.pipeline import

# process the next 200 candidates
PYTHONPATH=src .venv/bin/python -m server.pipeline run --cohort 200 --workers 8

# publish and inspect
PYTHONPATH=src .venv/bin/python -m server.pipeline status
```

Unattended loop:

```bash
scripts/run_pipeline.sh 200 8
```

Dashboard (no scanner loop):

```bash
SEAMOUNT_NO_SCAN=1 .venv/bin/uvicorn server.app:app --host 127.0.0.1 --port 8000
# http://127.0.0.1:8000/
```

## State

- `data/pipeline.sqlite3` — candidates, evidence, runs.
- `data/live.json` — the dashboard's only input.
- `data/candidates/` — imported artifacts.

Every external call is stored in `evidence` keyed by
`(feature_id, stage, version)`. Re-running a cohort never repeats a completed
stage.

## Stages

| Stage | Source | Cost |
|---|---|---|
| catalog | SIO/KW + SDUST/SIO2023 (69,770) | ms |
| tid | GEBCO TID 10–17 via NCEI identify | ~0.5 s |
| dem | DEM_global_mosaic relief | ~0.5 s |
| mag | EMAG2v3 peak-to-peak | ~0.5 s |
| sonar | NCEI mosaic / survey subset / GMRT | 2–4 s |

The first cohort of 200 processes in ~95 s with 8 workers. 5,785 candidates is
roughly 45 minutes of cheap stages; sonar is already cached for the 714 that
have coverage.

## Tiers

| Tier | Criteria | Meaning |
|---|---|---|
| **A** | TID ≥0.5 + DEM ≥300 m + magnetic ≥50 nT + sonar ≥300 m + catalog gap ≥20 km | expert-review set |
| **B** | ≥2 of those signals + catalog gap ≥20 km | probable |
| **C** | otherwise | gravity-only / weak |

Tier A is **not** confirmed. A direct depth measurement showing the edifice is
still required for a discovery claim.

## Full-ocean scan (2026-12-06)

`server.ocean_scan` ran the detector over all **2,160** global 5° tiles:

| Stage | Count |
|---|---:|
| Ocean tiles scanned | 2,160 |
| Raw candidates | 36,863 |
| Unique at 5 km | 36,753 |
| New to the pipeline | 31,394 |
| Pipeline total | 37,181 |

The new candidates are being processed by the same cohort runner. The 21,315
catalog-known rows skip external calls; the ~10,081 catalog-gap rows fetch
TID, DEM and magnetic evidence. A sonar pass follows on the top Tier-B rows.

## Current state (2026-12-06)

| Metric | Value |
|---|---:|
| Candidates | 37,450 |
| Processed | 37,450 |
| Catalog-known | 24,074 |
| Sonar-checked | 3,934 |
| Tier A | 132 |
| Tier B | 3,777 |
| Tier C | 9,467 |

`/` shows these counters and the recent multi-evidence candidates.

## Tier-B raw queue (2026-12-07)

`server.raw_queue --source tierb --limit 500 --workers 8` completed:
**500** rows, **233** with an NCEI multibeam track within 15 km, **86** within
5 km, **184** within 10 km. Output: `data/candidates/raw_survey_queue_b.csv`
(resumable cache `raw_survey_queue_b.jsonl`). These are track leads, not sonar
confirmations.

## Independent audit (2026-12-06)

```bash
PYTHONPATH=src .venv/bin/python -m server.random_audit --n 300 --workers 8
PYTHONPATH=src .venv/bin/python -m server.audit_b
PYTHONPATH=src .venv/bin/python -m server.audit_combine
PYTHONPATH=src .venv/bin/python -m server.regional_probe
PYTHONPATH=src .venv/bin/python -m server.regional_measure
```

The audit samples the 9,442 non-sonar candidates by ocean basin and 30° latitude
band. It writes `data/candidates/random_audit_sample.csv`,
`random_audit_summary.json`, `audit_b_census.csv`, and
`random_audit_combined.json`. The regional pass writes
`data/candidates/regional_coverage.csv`.

Result: **2/9 direct-NCEI confirmations (22.2%, Wilson 95% CI 6.3–54.7%)**,
**2.35% direct coverage**, **~32 expected confirmed** after conditioning on
coverage. See `docs/RANDOM_AUDIT.md` and `docs/REGIONAL_ARCHIVES.md`.

## Next

1. Expert review: 15 finalists, the 2 audit survivors, and the EMODnet
   Tyrrhenian candidate (`sm-cc1e6544d5b3`).
2. MB-System batch processed 102 track leads: 20 sonar-confirmed, 10 clean
   survivors. Process the remaining 131 close-track leads if needed.
3. Request the JAMSTEC Pacific-transit MBES from DARWIN; the NCEI layer only
   exposes the YOKOSUKA track.
4. Expand the random audit to ~2,000 candidates if a tighter precision interval
   is required.
5. Refresh the GEBCO/SIO/SDUST catalogs and re-run the catalog screen before
   any external publication.
