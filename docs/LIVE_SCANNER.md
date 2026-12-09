# Live Scanner

> **Stopped by policy (2026-12-05):** gravity-only candidates are no longer
> emitted. Restart only with `SEAMOUNT_REQUIRE_SONAR=1`, which runs the NCEI/GMRT
> sonar patch check before emitting. See
> [`docs/SONAR_VERIFICATION.md`](SONAR_VERIFICATION.md).

The live scanner connects the frontend console to a running Python scan engine
over Server-Sent Events (SSE). It is a **digital-twin scan**: the detector,
inversion, scoring, dedup interfaces and event contract are real; the VGG tile
is synthesized so the system can run without staging the 640 MB SWOT grid and
the 7.5 GB GEBCO grid.

## Run

```bash
cd /Users/toprakgundogdu/Desktop/seamount-discovery
.venv/bin/uvicorn server.app:app --host 0.0.0.0 --port 8000
# open http://localhost:8000
```

The frontend auto-connects to `/v1/stream` when served from the backend. The
top-right pill shows **LIVE** when SSE is connected and **SIM** when the
browser has fallen back to local simulation.

The static-only preview still works:

```bash
cd frontend && python3 -m http.server 8123
# http://localhost:8123 — SIM mode
```

## What runs

| Process | File | Role |
|---|---|---|
| Scan engine | `server/scanner.py` | Builds 5° tiles, detects peaks, applies the false-positive funnel, inverts heights, scores, emits discoveries |
| Catalog index | `server/catalog.py` | Real SIO/KW `all.xyhrdnc` dedup (43,969 entries when staged) |
| Filter rules | `src/seamount_pipeline/filters.py` | Structure tensor, elliptical-Gaussian fit, chain alignment |
| Event bus | `server/state.py` | In-process pub/sub + scan state + filter counters + JSONL history |
| Daily research | `server/daily.py` | Failure mining, speed benchmark, memo, experiment seeding |
| API | `server/app.py` | Static UI, SSE, metrics, discoveries, research endpoints |

### Scan loop

Every **3.5 s**:

1. advance to the next 5° tile (4 sub-tiles per sector, then next sector);
2. synthesize a VGG tile with 2–3 Gaussian seamounts, correlated noise, a
   linear fracture-zone-like ridge, and a sub-threshold knoll;
3. run `find_candidates(..., return_rejects=True)`;
4. invert amplitude/width to height, volume and confidence;
5. emit at most one discovery per tile (throttled for a readable public feed);
6. record rejects for the daily failure miner;
7. publish `sector`, `discovery`, and `metrics` events.

The metrics loop adds `tile_area / 3.5` km² every second so the top counter
ticks smoothly rather than jumping on tile completion.

### Daily research loop

At startup + every `DAILY_REFRESH_SECONDS` (default 300 s in demo mode), the
agents:

- **FailureMinerAgent** — counts rejects by reason, samples five, writes
  hypotheses and experiments;
- **SpeedAgent** — benchmarks the vectorized detector + analytic inversion
  against a naive pixel-loop + grid-search baseline;
- **ResearchDirectorAgent** — merges the scan summary, failures, speed and
  next-day experiments into a memo;
- **Experiment seeding** — appends queued experiments to
  `data/research/ideas.jsonl`.

Production cadence: set `DAILY_REFRESH_SECONDS=0`; the loop then runs at
**23:55 UTC** every day. The demo cadence exists so the UI can show the loop in
motion without waiting a day.

## False-positive funnel

Every tile runs a cumulative funnel; the counts are in every `metrics` event and
in `GET /v1/filters`:

```
components → shape pass → morphology → catalog-novel → confidence → emitted
```

The reasons row names the dominant reject classes: `small_area`, `elongated`,
`linear_fabric`, `poor_gaussian_fit`, `off_center_peak`, `known_catalog`,
`low_confidence`, `sampled_out`.

The rules are literature-backed (see
[`FALSE_POSITIVE_FILTERING.md`](FALSE_POSITIVE_FILTERING.md)):

| Gate | Working threshold | Catches |
|---|---|---|
| Amplitude | 12 E (~3× local MAD) | noise, weak anomalies |
| Area | 30 km² sub-km / 50 km² standard | pixel noise, sub-resolution blobs |
| Ellipse | aspect ≤ 2.5, circularity ≥ 0.35, Jaccard ≥ 0.60 | ridges, irregular fragments |
| Structure tensor | coherence > 0.70 with aspect > 1.8 | abyssal hills, FZ ridges, ridge flanks |
| Gaussian fit | R² ≥ 0.35, centre fraction ≥ 0.45, axis ratio ≥ 0.30 | multi-peak, off-centre, non-Gaussian |
| Chain | ≥ 4 aligned similar-aspect candidates in 60 km / 15° | fracture-zone/ridge lineaments |
| Catalog | scaled radius, height ratio 0.5–2.0 | known SIO/KW features |
| Confidence | ≥ 0.50 | ambiguous evidence |

The SIO/KW catalog is loaded from `data/sio/all.xyhrdnc` (43,969 rows) when
present; the test suite skips the catalog test if the file is absent. The catalog
match is a hard reject (`known_catalog`).

## Verification status (current)

> **2026-12-05 fix:** live verification and impact context were being called with
> `(lon, lat)` swapped. That is why old cards showed `TID pending` and `0%`
> multibeam everywhere. New emissions are correct; old history rows are
> recomputed by `server.reconcile`.

| Layer | Status | Effect |
|---|---|---|
| SIO/KW catalog | **live** — 43,969 rows | `known_catalog` hard reject |
| GMRT swath polygons | **live** — 1,684 polygons | 25-point coverage sample |
| NCEI multibeam footprints | **live** — 3,885 polygons; remote in live, local in batch | 25-point coverage sample |
| IHO DCDB industry tracklines | **live** — `multibeam_datasets/MapServer/2`; buffered 1.5 km | adds industry/non-US multibeam coverage |
| IHO CSB tracklines | **live** — `csb/MapServer/1`; buffered 0.25 km | single-beam/underway evidence |
| GEBCO TID | **live via NCEI identify** — GEBCO_2024 TID raster | **5-point** direct (10–17) fraction; `direct_tid` hard reject |
| Verification cache | **live** — `data/verification_cache.jsonl` | repeat coordinates skip the network (version-keyed) |
| ETOPO 2022 depth | **live** — 0.25° median base depth | replaces the 4,000 m prior |
| GlobSed | **pending** — NCEI download redirect stalls | sediment prior (200 m), not measured |
| Cables | **live** — 734 TeleGeography features | `impact` shows nearest cable distance |
| WDPA MPAs | **live** — on-demand marine query | `impact` shows MPA name |

The card shows `X% public multibeam · Y% direct TID`, where the multibeam number
is the union of GMRT + NCEI + DCDB + CSB. A direct-TID or sonar-covered
candidate is rejected before it reaches the feed. This is **not** proof that no
ship passed: naval and proprietary surveys are not fully represented, and a
trackline is buffered, not a measured swath width.

Every verification result carries `radius_km` and a `layers` block naming the
source, polygon count, sampling rule, buffer width and fetch timestamp. GMRT,
NCEI and DCDB use the same 25-point rule; trackline layers integrate buffered
area because a 0.5–3 km swath almost never hits a point sample.

Confidence inputs are no longer random: catalog distance comes from the SIO/KW
index, track distance from the nearest GMRT polygon, and base depth from the
ETOPO median. Sediment is still a 200 m prior and is labelled as such in
`confidence_inputs` on each discovery.

## Live shadow A/B

While the default profile runs, the scanner evaluates the **recall-first**
profile on the same tile without emitting. `/v1/filters` returns a `shadow`
block:

```json
"shadow": {"components": 830, "morph_pass": 205, "catalog_reject": 122,
           "conf_035": 83, "conf_050": 82, "refit_050": 9, "refit_060": 7}
```

This is a live estimate of what the canary would have found, with no second
process and no second `seen_cells` index. `refit_050`/`refit_060` use the
retrained logistic model. It is not a replacement for the held-out canary: the
shadow cannot apply sonar/TID verification to candidates it would emit.

## Confidence modes

```bash
SEAMOUNT_CONFIDENCE=hand ./server/run.sh     # default, legacy hand weights
SEAMOUNT_CONFIDENCE=refit ./server/run.sh    # retrained logistic (AUC 0.80)
SEAMOUNT_CONF_THRESHOLD=0.50                 # default threshold
```

The refit model is `data/research/confidence_model.json`. On 75 charted
positives vs 40 visual negatives it gives 94.7% precision at 0.50 and 97.1% at
0.60; at the current emission rate it mostly changes *which* candidate is
emitted, not how many. `/v1/filters` reports `confidence_mode` and the active
threshold.

## Filter profiles (experiment canary)

`docs/EXPERIMENTS.md` measured three morphology profiles. They are selectable
without editing code:

```bash
SEAMOUNT_FILTER_PROFILE=current ./server/run.sh    # default (aspect 2.5, R2 0.35)
SEAMOUNT_FILTER_PROFILE=balanced ./server/run.sh   # aspect 3.0, R2 0.35, centre 0.40
SEAMOUNT_FILTER_PROFILE=recall ./server/run.sh     # aspect 3.5, R2 0.30, centre 0.35, coherence 0.85
```

`/v1/filters` returns the active `profile` and its thresholds. Use one profile
per scan session: changing profile against the same `seen_cells.json` mixes
operating points in the candidate log.

## Batch reconcile / verify everything

The live scan is append-only. To verify the whole history instead of only new
events:

```bash
kill $(cat data/server.pid) 2>/dev/null || true
PYTHONPATH=src .venv/bin/python -m server.reconcile \
    --resume --workers 6 --update-seen
./server/run.sh
```

This reads all discovery entries, deduplicates at 5 km, runs SIO/KW catalog
matching, GMRT + NCEI + DCDB + CSB coverage, 5-point TID, and optionally
cables/MPA. Output: `data/candidates/reconciled.jsonl`,
`data/research/reconcile_summary.json`.

- `--resume` reuses rows already carrying the current verification stack; old
  rows (pre-DCDB) are re-verified, so the first resume run is the expensive one.
- `--workers N` parallelises verification (default 4; TID concurrency is capped
  at 8 globally).
- `--skip-tid`, `--skip-dcdb`, `--skip-csb` cut external calls when services are
  slow.
- Results are cached in `data/verification_cache.jsonl`; delete it to force a
  refresh after a layer update (or bump `CACHE_VERSION`).

Do not delete the raw SWOT/GEBCO/catalog layers.

**Current snapshot (2026-12-05):** 40,252 history records → **5,785 unique**
features at 5 km; **3,903 novel**, **1,536 direct-TID**, **295 sonar-covered**,
**51 catalog**. Verification cache: 5,754 rows. Live `seen_cells`: 5,794.

### Dedup layers (they do different jobs)

| Layer | Key | Purpose |
|---|---|---|
| Live cell index | 0.05° cell (~5.5 km) in `data/seen_cells.json` | Stops the running scanner re-emitting the same seamount on the next sector pass |
| Batch clustering | true geodesic 5 km, keep highest confidence | Collapses sector-overlap repeats into one row; keeps `n_observations` and `source_ids` |
| Catalog match | SIO/KW scaled radius + height ratio 0.5–2.0 | Flags known seamounts; does **not** merge or delete them |
| Sonar / TID | GMRT + NCEI + DCDB + CSB coverage, GEBCO TID | Novelty class (already surveyed vs. unsampled); not dedup |

Deleting history is **not** required to verify. Keep `data/scan_history.jsonl`
because the repeat count is evidence: a feature seen on several independent
passes is stronger than a single-pass detection. Only remove it if you want a
fresh candidate slate, and back it up first.

## API

| Endpoint | Returns |
|---|---|
| `GET /v1/stream` | SSE: `metrics`, `sector`, `discovery` events |
| `GET /v1/metrics` | Current scan snapshot, including filter counters |
| `GET /v1/filters` | Filter funnel counts, rules, active profile and `shadow` counters |
| `GET /v1/stats` | Reconciled table counts by status |
| `GET /v1/review` | Priority review queue (highest-confidence novel candidates) |
| `GET /v1/export/reconciled.csv` | Flat export of the reconciled table |
| `GET /v1/export/reconciled.geojson` | GeoJSON export of the reconciled table |
| `GET /v1/verify?lat=&lng=&radius_km=` | Operator probe of the verification stack |
| `GET /v1/discoveries` | Last 100 discoveries |
| `GET /v1/research/latest` | Structured daily memo |
| `POST /v1/research/run` | Force a fresh memo (demo/operator) |
| `GET /v1/research/memo` | Markdown memo |
| `GET /v1/research/ideas` | Queued experiment ideas |
| `GET /health` | Mode, tiles, candidate count, subscriber count |

## SSE contract

```text
data: {"type":"metrics","data":{"scanned":148700102,"percent":41.1,"candidates":1302,"tiles":16,"sector":{...},"tile":{...},"mode":"synthetic"}}

data: {"type":"sector","data":{"index":5,"name":"Drake Passage","lat":-58.2,"lng":-65.0,"tile":"T00016","area_km2":...}}

data: {"type":"discovery","data":{"id":438,"lat":-55.1,"lng":-67.2,"height":780,"vgg":24.6,"status":"candidate","sonar":"0 ship tracks · TID 44","impact":"...","depth":3480,"confidence":0.91,"volume_km3":19.7,"sector":"Drake Passage","tile":"T00016"}}
```

## Artifacts

| Path | Contents |
|---|---|
| `data/scan_history.jsonl` | Append-only discoveries and rejects |
| `data/research/daily/YYYY-MM-DD.md` | Full daily memo |
| `data/research/latest.json` | Structured latest memo for the API/operator |
| `data/research/ideas.jsonl` | Queued next-day experiments |
| `data/server.log` | Uvicorn log |

## Real grid adapter

The engine automatically uses `data/curv_SWOT_06.nc` when it is present:

```bash
curl -L --fail -o data/curv_SWOT_06.nc \
  https://topex.ucsd.edu/pub/global_grav_1min_SWOT/curv_SWOT_06.nc
```

- The NetCDF is read tile-by-tile with `netCDF4`; no global array is loaded.
- The mode becomes `real_vgg_depth_prior`: the VGG is real, but the base-depth
  prior is a constant 4,000 m until GEBCO is staged.
- **Honesty in this mode:** GMRT + NCEI multibeam and NCEI/GEBCO TID are
  queried per candidate; cables and WDPA MPAs are loaded as impact context.
  GlobSed is still pending, and the confidence score uses placeholder track
  distance, so treat it as a ranking heuristic, not a verified probability.
- If the file is absent, unreadable, or a tile has too many fill values, the
  engine falls back to the synthetic tile for that tile.
- To add GEBCO, replace `depth_prior_m` with a tile read from the GEBCO grid and
  change the mode to `real_vgg_gebco`.

The rest of the scan loop — detection, inversion, scoring, dedup hooks, SSE —
is unchanged. The mode is reported on `/health` and in every metrics payload so
the UI never implies more fidelity than it has.

## Operational notes

- The scanner is CPU-light: 300×300 tiles, SciPy filters, analytic inversion.
- The daily speed benchmark runs in a worker thread so SSE stays responsive.
- The event bus drops the oldest event if a subscriber falls behind; SSE
  `metrics` events are periodic, so a slow client catches up on the next tick.
- CORS is open for local development; tighten it for production.
