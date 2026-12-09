# Statistical and Geophysical Verification — 2026-12-06

> **Update:** the 30.0% precision below is the sonar-subset rate, not a global
> rate. The independent random audit in [`RANDOM_AUDIT.md`](RANDOM_AUDIT.md)
> found 15/56 direct-NCEI confirmations (26.8%, Wilson 95% CI 17.0–39.6%) and
> ~3.62% direct coverage in the non-sonar pool. The defensible
> coverage-conditioned projection is **~89** confirmed candidates, not 2,828.
> The full-pool screen also found that 7,741 of the 9,442 rows are land/above
> sea level; the ocean pool is 1,701. See `GLOBAL_GEOPHYSICS.md`.
> Read the 30% figure as a Tier-B-dominated selection rate, not a census.

The four checks requested, run on the review pool (132 Tier A + 90 credible B+).

## 1. Empirical precision from the sonar subset

| Sonar outcome | Count |
|---|---:|
| sonar-confirmed | **1,158** |
| rejected shape | 2,708 |
| no data | 68 |
| **measured total** | **3,866** |

Empirical precision: **1,158 / 3,866 = 30.0%**  
Wilson 95% CI: **28.5% – 31.4%**

By tier:

| Tier | Confirmed / measured | Precision |
|---|---:|---:|
| A | 131 / 132 | 99.2% (by construction) |
| B | 1,027 / 3,695 | 27.8% |
| C | 0 / 39 | 0% |

Projection to the **9,442 non-sonar candidates**:

> 0.300 × 9,442 ≈ **2,828** expected sonar-confirmed candidates  
> 95% range ≈ **2,691 – 2,965**

**Caveat:** the sonar-checked subset is not random. It is biased toward
surveyed areas and toward candidates that survived the gravity filters.
Treat 30% as an upper-bound prior, not a census.

## 2. Independent VGG_34 cross-check

Downloaded the independent altimetry VGG_34 grid (`curv_34.1.nc`) and sampled
the candidate centre:

| Set | V34 centre ≥12 E |
|---|---:|
| Tier A | 126 / 132 (95.5%) |
| Credible B+ | 87 / 90 (96.7%) |
| **All** | **213 / 222 (95.9%)** |
| Final 15 | 14 / 15 (93.3%) |

Nine candidates are absent at the centre in V34. They are flagged for
single-pass/instrument review. Because V34 is a different altimetry compilation,
this is a real anti-glitch check, not a SWOT-only fit.

## 3. Gaussian fit and radial symmetry

R² distribution on the 222-row check set:

| R² threshold | Count |
|---:|---:|
| ≥0.40 | 129 |
| ≥0.50 | 44 |
| ≥0.60 | 14 |
| ≥0.75 | **2** |

**R² ≥0.75 is too strict for SWOT VGG.** Even the 15 sonar-confirmed finalists
have R² 0.35–0.57 (median ~0.43). R² is a ranking feature, not a truth gate.
The working Gaussian tier is **R² ≥0.50 with centre ≥0.6, aspect ≤1.8,
coherence ≤0.7**: 28 rows.

The 15 finalists all have centre fraction ≥0.84, aspect ≤1.79, and sonar
relief ≥432 m; they pass the radial-symmetry part even when R² is modest.

## 4. Sediment and trench masks

GlobSed v3 (5 arcmin) was downloaded from the Caltech Data mirror.

| Check | Count / result |
|---|---:|
| Sediment ≥500 m | 44 / 222 |
| Sediment ≥1,000 m | 20 / 222 |
| Within 50 km of a PB2002 boundary | 13 / 222 |
| **Geophysically clean** (Gaussian + no >1,000 m sediment + no trench <50 km) | **23** |

The 15 strict finalists:

- maximum sediment thickness **386 m**,
- **0** within 50 km of a plate boundary,
- 14/15 present at the centre in VGG_34.

So the sediment/trench masks do **not** remove the strict finalists; they
remove 20 high-sediment and 13 near-trench candidates from the wider pool.

## Combined picture

| Pool | Count |
|---|---:|
| Strict finalists | 15 |
| Geophysically clean wider set | 23 |
| Credible B+ | 90 |
| Projected sonar-confirmed from non-sonar pool | ~2,828 (prior) |

The projection is the statistically honest way to say “thousands are likely,”
but it is a prior, not a verified census. The only way to turn it into a count
is more sonar.

Files: `data/candidates/geophysical_checks.csv`,
`data/candidates/geophys_clean.csv`, `data/candidates/cross_grid.csv`,
`data/curv_34.1.nc`, `data/globsed/GlobSed-v3.nc`.

## 5. Final-15 catalog recheck (10–15 km)

Checked each of the 15 against GEBCO Gazetteer (MultiPoint), SIO/KW
(includes Gevorgian & Sandwell 2023 / SIO2023) and SDUST2026SM:

| Catalog | Nearest of the 15 | Within 15 km |
|---|---:|---:|
| GEBCO Gazetteer | **44.6 km** (Zhengtingfang) | **0/15** |
| SIO/KW + SIO2023 | **21.0 km** (SIO-04691) | **0/15** |
| SDUST2026SM | **21.0 km** | **0/15** |

Yao Yu et al. (2024, *Science*) released SWOT VGG/gravity grids
(`SWOT_VGG` repo, `dot.cls21.grd`), not a separate point-seamount catalog.
There is no independent Yu table to match against; the SWOT VGG used here is
that data family. The 2025 “expanding the catalog” work is not a downloadable
catalog yet.

Full table: `data/candidates/final_15_catalog_check.csv`.

## 6. Final-15 sediment/trench/cross-grid

| Check | Result |
|---|---:|
| Max GlobSed thickness | **386 m** (all <500 m) |
| Within 50 km of a plate boundary | **0/15** |
| VGG_34 centre ≥12 E | 14/15 |
| VGG_34 anomaly ≥12 E within 0.35° | **15/15** |

So the sediment/trench masks do not remove any strict finalist, and the
independent VGG_34 grid contains a matching anomaly near all 15.

## 7. Ascending vs descending

The staged `curv_SWOT_06.nc` contains only a combined `z` field, with no
ascending/descending split. The independent-grid equivalent was performed with
VGG_34 (CryoSat-2/Jason/SARAL altimetry). A true SWOT asc/desc split would
require the separate level-2 gravity products, which are not staged.
