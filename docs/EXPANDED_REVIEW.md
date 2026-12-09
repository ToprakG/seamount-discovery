# Expanded Review — 2026-12-06

This is the widened set after the 15-finalist pass.

## 1. Review of the 8 second-tier survivors + 166 Tier B+

| Decision | Count |
|---|---:|
| **credible** | **90** |
| second tier | 66 |
| reject | 18 |

Of the 90 credible:

| Provider | Count |
|---|---:|
| NCEI | 13 |
| GMRT | 77 |

The 8 second-tier A survivors (6 possible catalog offsets, 1 near the EPR,
1 transitional) are included as second-tier rows.

Criteria for "credible": sonar relief ≥300 m, base ≥1,500 m, catalog gap ≥20 km,
shape aspect ≤1.8, radius ≥1.5 km, offset ≤0.06°, intraplate setting, and no
GEBCO name within 50 km. GMRT rows carry the predicted-bathymetry caveat.

Files: `data/candidates/expanded_review.csv`, `data/candidates/tier_b_sonar.csv`.

## 2. Raw survey tracks

- All 166 Tier B+ candidates were already queried against NCEI tracklines.
- Only **3** have a track within 15 km:
  - `sm-5e6d781b6dc7` — 1.7 km, Nikolaj Strakhov, survey 1687
  - `sm-956527bd50fc` — 9.1 km, NBP1402, survey 3427
  - `sm-fc0ab636bf53` — 14.9 km, NOAA Surveyor AMLR92T, survey 1112
- A 500-candidate Tier-B track query is running; output will be
  `data/candidates/raw_survey_queue_b.csv`.
- MB-System processing is still blocked on this host: the `mbari/mbsystem`
  container pull failed with an overlayfs I/O error. The queue is ready for a
  machine with MB-System installed.

## 3. Crowdsourced / single-beam

Probed the 90 credible B+ rows:

| Source | Hits |
|---|---:|
| NOS hydro footprints | 2 |
| CSB line footprints | 11 |
| GA regional depth | 5 |

The CSB pointstore remains empty at the preview endpoint, so the 11 CSB hits
are track footprints, not dense soundings. NOS hits are US Gulf rows.

File: `data/candidates/source_coverage.csv`.

## 4. Regional archives

- Geoscience Australia `Bathymetry_Topography` identify returned deep values
  (-4.1 to -4.9 km) for 5 rows in the Australian/Indian region.
- EMODnet/NIWA/JAMSTEC/USGS are not yet adapted; their coverage of the current
  credible set is limited.

## Combined credible pool

| Pool | Count |
|---|---:|
| 15 strict finalists | 15 |
| 90 B+ credible | 90 |
| 8 second-tier A | 8 |

Up to **113** candidates are now in the review pool, but only 15 have the
strictest context filter. The next lift is MB-System processing or a survey
campaign, not another catalog pass.
