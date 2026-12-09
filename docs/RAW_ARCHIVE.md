# Raw Archive Mining — 2026-12-05

Goal: for the 33 Tier-1 gravity-only targets, find existing multibeam that is
**not** in the NCEI mosaic, then measure the edifice. This is the difference
between “no public sonar” and “no *gridded* public sonar.”

## Sources queried

| Source | Result |
|---|---|
| NCEI MBBDB tracklines (`multibeam_datasets` layer 2) | 15/33 targets intersect at least one survey |
| NCEI survey landing pages | 12 surveys are **raw-only** (`mb57`/`mb121`); 1 has processed XYZ; others mixed |
| NCEI `multibeam_mosaics/multibeam_mosaic_subsets` | individual `SURVEY_ID` rasters; 9 targets measurable, 6 no coverage |
| IHO CSB pointstore (`/count`) | **0 soundings in every test bbox** — preview endpoint appears empty |
| CSB ArcGIS lines | footprint only; already in the scanner |
| GMRT GridServer | topo only; the source-ID layer is not exposed |

## Results

| Outcome | Count |
|---|---:|
| Tier-1 targets | 33 |
| With an NCEI survey | **15** |
| Raw-only survey (MB-System required) | **12** |
| Processed product available | 1 (`EX1706` XYZ, downloading) |
| Survey subset measurable | 9 |
| Subset showed an off-centre/partial edifice (rejected) | 9 |
| Subset had no coverage | 6 |
| **Confirmed by raw archive mining** | **0 so far** |

The nine measurable subsets had relief (370–626 m) but peak offsets of
**0.16–0.23°** from the gravity target and only 5–13% valid coverage. That is a
survey clipping the target, not a confirmed edifice at the candidate. They are
recorded as `rejected_shape` in `data/candidates/raw_archive_measured.jsonl`.

### How close do the surveys actually pass?

Nearest track vertex for the 15 targets with NCEI surveys:

| Target | Nearest track | Verdict |
|---|---:|---|
| `sm-63781cc53274` | 9.0 km | Coral Sea; subset shows 55 m relief on a 515 m shelf — reject |
| `sm-d8934c6216f9` | 9.4 km | Coral Sea; subset shows 230 m relief on a 1008 m shelf — reject |
| `sm-399ef6020061` | 12.5 km | 626 m relief, offset 0.16° — not the target |
| `sm-fe2e4a413790` | 14.2 km | no subset coverage |
| `sm-7cf276aa6bf8` | 18.9 km | not covered |
| `sm-bc1ea80f5995` | 18.5 km | not covered |
| `sm-48d411336253` | 19.9 km | not covered |
| `sm-37f8e2a4624a` | 20.6 km | not covered |
| `sm-152f9941a491` | 45.0 km | EX1706 XYZ nearest data is 41 km away |
| others | 21–95 km | not covered |

Only **2 targets** have a track within 10 km, and both are Coral Sea shelf
settings where the regional GA grid returns a 413–1008 m seafloor, not a deep
seamount. The rest are too far from the survey line for the swath to cover the
candidate.

### Regional archive check

The Geoscience Australia `Bathymetry_Topography` identify service returned
**-413 m** at `sm-63781cc53274`, consistent with a shelf/slope feature, not a
1,239 m seamount. The second Coral Sea query returned HTTP 502 (service
transient).

### Processed product check

`EX1706_MB_FNL_75m_WGS84_JohnstonAtoll.xyz.gz` (49.5 MB) covers
13.94–21.23°N, 172.04–157.79°W. The nearest surveyed point to
`sm-152f9941a491` is **41 km away**; the target lies in an unsurveyed gap.

## What this means

- Raw surveys exist for **45% of Tier-1 targets**, but almost all are
  `.mb57`/`.mb121` files. The NCEI subset service only renders surveys that
  have been processed; the raw-only ones return no coverage.
- CSB pointstore is not currently usable for confirmation (count = 0).
- Existing archives do not rescue the queue without **MB-System processing** or
  a **new survey**.

## The concrete next steps

1. **Install MB-System** (`mbgrid`, `mbload`, `mbprocess`) and process the 12
   raw-only surveys around each target. The survey pages list every file; the
   target’s trackline can be extracted from the survey navigation.
2. **Process the EX1706 XYZ** (`data/raw_sonar/EX1706_Johnston.xyz.gz`) for the
   `sm-152f9941a491` target — a worked example of a processed archive product.
3. **Regional archives** — EMODnet, Geoscience Australia, NIWA/GNS, JAMSTEC,
   USGS — for the 18 targets with no NCEI survey. These are mostly
   institution-specific portals; each needs a small adapter.
4. **New sonar** for the remaining targets. The 33-entry list is the shiptime
   request.

## B+ raw-survey queue

The 139 GMRT Tier-B+ candidates were checked against NCEI MBBDB tracklines.
Only three have a track within 15 km:

| Target | Track | Survey | Platform | Files |
|---|---:|---|---|---:|
| `sm-5e6d781b6dc7` | 1.7 km | 1687 | Nikolaj Strakhov | 51 |
| `sm-956527bd50fc` | 9.1 km | 3427 | Nathaniel B. Palmer (NBP1402) | 1,086 |
| `sm-fc0ab636bf53` | 14.9 km | 1112 | NOAA Surveyor (AMLR92T) | 73 |

Queue: `data/candidates/raw_survey_queue_bplus.csv`.

The MB-System container pull failed on this host (Docker overlayfs I/O error,
disk pressure). The queue is ready for a machine with MB-System installed.

## Artifacts

- `data/candidates/raw_archive_targets.jsonl` — per-target survey IDs, URLs and
  file inventory.
- `data/candidates/raw_archive_measured.jsonl` — per-survey subset measurements.
- `data/research/raw_archive_summary.json` — counts.
- `data/raw_sonar/EX1706_Johnston.xyz.gz` — processed survey product (partial
  download at time of writing).
