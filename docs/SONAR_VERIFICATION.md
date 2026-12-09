# Sonar Verification — 2026-12-05

**Policy: a candidate is gravity-only until independent sonar or expert review
confirms an edifice. Gravity-only candidates are not discoveries.** The live
scanner is stopped.

## Data pulled

| Source | Content | Use |
|---|---|---|
| SIO/KW `all.xyhrdnc` | 43,969 entries | legacy catalog identity |
| SDUST2026SM + SIO2023 | **69,770 entries**, GEBCO_2026 summit depth + TID | full catalog identity (GitHub mirror of the Zenodo/ESSD dataset) |
| GEBCO Undersea Feature Names | 2,645 polygons/names | naming and cross-check |
| NCEI Multibeam Mosaic | direct multibeam depth (ImageServer) | **independent sonar** |
| GMRT GridServer | bathymetry grid (topo; may blend predicted) | sonar fallback |
| GMRT / NCEI / DCDB / CSB footprints | coverage polygons/tracklines | whether sonar exists |
| SIO/KW `good.xyhrdnc` | 39,399 modelled entries | optional clean positive set |

## What survives the full catalog

| Classification | Count |
|---|---:|
| Unique 5 km features | 5,785 |
| Within 20 km of the 69,770-entry catalog | **2,703** |
| Catalog match with direct summit TID (10–17) | 774 |
| Catalog match, summit predicted (TID 40/unknown) | 1,758 |
| No catalog within 20 km, sonar/TID present | 714 |
| of those, >300 m sonar relief | 152 |
| conservative shape filter (round, offset ≤0.05°, radius ≥1.5 km) | 39 |
| **visually clean, isolated cones** | **14** |

The previous “3,903 novel” count was a **catalog gap**: the 69,770-entry census
removes 2,703 of them within 20 km, and 2,459 have no catalog and no sonar at
all.

## The 14 clean sonar cones

| # | ID | Lat | Lon | Relief | Gravity height | Aspect | Radius | Catalog gap | Provider |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `sm-b9d064bfc0ba` | -32.20 | -144.95 | 937 m | 1045 m | 1.18 | 1.7 km | 46 km | GMRT |
| 2 | `sm-167127cf2d04` | 4.79 | -126.33 | 861 m | 450 m | 1.29 | 3.0 km | 25 km | **NCEI** |
| 3 | `sm-8a9c95a6a837` | -25.02 | -174.35 | 860 m | 528 m | 1.51 | 2.6 km | 72 km | GMRT + NCEI check |
| 4 | `sm-0df69a98b3be` | 39.33 | -135.88 | 846 m | 450 m | 1.35 | 2.4 km | 21 km | **NCEI** |
| 5 | `sm-ea97fd3a42f9` | -60.30 | -96.20 | 833 m | 527 m | 1.17 | 3.5 km | 23 km | GMRT |
| 6 | `sm-2382b8b5030d` | 20.02 | -94.25 | 806 m | 793 m | 1.16 | 4.9 km | 27 km | GMRT |
| 7 | `sm-1c453f5506c3` | 47.62 | 172.24 | 772 m | 450 m | 1.79 | 2.5 km | 73 km | **NCEI** |
| 8 | `sm-030bee78e784` | -35.05 | -141.08 | 722 m | 450 m | 1.35 | 3.9 km | 32 km | GMRT |
| 9 | `sm-e8ca39d7ef26` | 48.30 | -179.20 | 690 m | 518 m | 1.03 | 3.5 km | 69 km | GMRT |
| 10 | `sm-0fbabe299267` | -15.41 | 80.23 | 610 m | 455 m | 1.24 | 3.8 km | 58 km | GMRT |
| 11 | `sm-d3663cebd7e2` | -1.60 | -119.38 | 596 m | 488 m | 1.22 | 3.1 km | 287 km | GMRT |
| 12 | `sm-47e8d7ab67f8` | 39.97 | 163.48 | 552 m | 450 m | 1.08 | 4.3 km | 35 km | GMRT |
| 13 | `sm-c133eaecef1f` | 18.71 | 150.24 | 504 m | 450 m | 1.51 | 5.8 km | 74 km | GMRT |
| 14 | `sm-956527bd50fc` | -52.93 | 137.90 | 432 m | 535 m | 1.37 | 3.5 km | 30 km | GMRT |

CSV: `data/candidates/sonar_vetted.csv`.

**Four** have NCEI confirmation: `sm-167127cf2d04`, `sm-0df69a98b3be` and
`sm-1c453f5506c3` are primary NCEI; `sm-8a9c95a6a837` is GMRT-primary but an
NCEI cross-check shows 584 m of relief. The other ten rely on GMRT, which can
blend predicted bathymetry; treat them as **sonar-likely**, not direct.

## Are these 99% real?

No. The pipeline now requires:

1. no catalog entry within 20 km of the 69,770-entry census,
2. public multibeam coverage,
3. ≥300 m measured relief at the candidate,
4. a single near-circular edifice with the peak within ~5 km.

That is much stronger than a gravity peak, but 99% needs:

- a reviewer to inspect the full swath and confirm it is not a ridge, slump,
  canyon wall, or swath edge,
- a second independent survey where possible,
- a published name/catalog cross-check.

The four NCEI-direct cones are the strongest; they are the ones I would send
for expert review first. The GMRT-only ten need the source-ID check before
being called sonar-confirmed.


## The gravity-only queue

"Gravity-only" means: no catalog entry within 10 km, no public multibeam /
DCDB / CSB coverage at the candidate, and the GMRT/NCEI patch has no measured
relief. The only evidence is the SWOT VGG anomaly.

| Queue | Count | Meaning |
|---|---:|---|
| gravity-only | 2,459 | no catalog within 10 km and no sonar |
| ...beyond 20 km from a catalog | 2,368 | strongest catalog-gap subset |
| Tier 1 targets | **33** | height 600–3,000 m, confidence ≥0.9, ≥2 observations, isolation ≥30 km, catalog gap ≥50 km |
| Tier 2 targets | 1,324 | looser cuts |

`data/candidates/gravity_only_targets.csv` holds the 33 Tier-1 targets, sorted
by height × confidence × repeat observations.

They are **not discoveries and are not emitted**. The next options are:

1. **Chase existing sonar not in the public footprint.** Done for Tier-1:
   15/33 have NCEI surveys, 12 are raw-only, 1 has a processed XYZ, and none
   confirm the target (nearest tracks are 9–95 km away; see
   [`RAW_ARCHIVE.md`](RAW_ARCHIVE.md)). CSB pointstore returned 0 soundings.
   Remaining: MB-System processing of the 12 raw surveys and regional archives
   (EMODnet, GA, NIWA/GNS, JAMSTEC, USGS).
2. **Target new sonar.** A single multibeam transit confirms or rejects a
   target; 33 is a realistic shiptime ask.
3. **Opportunistic platforms.** Saildrone, research cruises, fishing/charter
   vessels, Seabed 2030 partners.
4. **Keep them in the queue.** Do not promote them until a sonar patch shows an
   edifice or an expert signs off.

## Reproduce

```bash
PYTHONPATH=src .venv/bin/python -m server.crossmatch
PYTHONPATH=src .venv/bin/python -m server.sonar_confirm --workers 6
PYTHONPATH=src .venv/bin/python -m server.sonar_review
```

Artifacts: `data/candidates/crossmatched.jsonl`, `sonar_confirmed.jsonl`,
`sonar_review.jsonl`, `sonar_vetted.csv`, `data/research/sonar_summary.json`,
and contact sheets in `data/labels/sonar_sheets/`.

## Scanner policy

The scanner is **stopped**. Before restarting, use the sonar gate:

```bash
SEAMOUNT_REQUIRE_SONAR=1 SEAMOUNT_CONFIDENCE=refit \
SEAMOUNT_CONF_THRESHOLD=0.5 ./server/run.sh
```

With `SEAMOUNT_REQUIRE_SONAR=1`, a candidate that does not measure as
`sonar_confirmed` is recorded as a failure and is **not** emitted. Gravity-only
candidates never enter the feed.
