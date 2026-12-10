# Independent Random Audit — 2026-12-08

## Question

The 30.0% sonar-subset precision was measured on 3,866 candidates that had
sonar coverage. Sonar coverage is not random, so that rate cannot be projected
onto the 9,442 non-sonar candidates without an independent sample.

This audit draws a random sample from the 9,442 non-sonar pool, stratified by
ocean basin and 30° latitude band, and measures each candidate with the same
direct NCEI multibeam check used by the pipeline.

## Design

| Item | Value |
|---|---:|
| Population | **9,442** non-sonar, catalogue-clear candidates |
| Population tier mix | **15 B · 9,427 C** (no Tier A) |
| Strata | **23** ocean-basin × 30° latitude bands |
| Random Tier-C sample | **1,500** |
| Tier-B census | **15 / 15** |
| Seed | `20261206` |
| Measurement | 0.30° NCEI mosaic patch, same relief/offset/valid-fraction rules |
| Headline estimator | direct NCEI only; GMRT fallback reported separately |

Three Tier-B rows landed in the 1,500 random draw; they are excluded from the
C estimate and the full 15-row B census is used instead.

## Results

### Direct NCEI measurements

| Group | Direct coverage | Measured | Confirmed | Precision | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Tier-C random sample | 54 / 1,500 (3.6%) | 54 | **14** | **25.9%** | 16.1–38.9% |
| Tier-B census | 2 / 15 (13.3%) | 2 | **1** | **50.0%** | 9.4–90.6% |
| **Combined** | **56 / 1,515** | **56** | **15** | **26.8%** | **17.0–39.6%** |

The five context-clean survivors:

| Feature | Tier | Lat | Lon | Relief | Offset | Catalog gap | Sediment | Plate |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `sm-00f7478069cd` | B | -14.94 | -137.54 | 1,313 m | 0.039° | 20.9 km | 100 m | 2,469 km |
| `sm-788038436498` | C | 12.28 | -156.50 | 1,087 m | 0.039° | 62.1 km | 197 m | 3,519 km |
| `sm-633915477111` | C | 10.31 | -98.59 | 843 m | 0.023° | 31.8 km | 99 m | 524 km |
| `sm-a06faa6692ee` | C | 15.26 | -108.68 | 723 m | 0.023° | 33.6 km | 18 m | 358 km |
| `sm-3a115c98a489` | C | -62.56 | -142.71 | 487 m | 0.072° | 24.4 km | 77 m | 519 km |

These are **sonar-confirmed review candidates**, not expert-confirmed
discoveries. File: `data/candidates/audit_survivors.csv`.

### Coverage — still the binding constraint

- **3.6%** of the random Tier-C sample had a direct NCEI mosaic patch.
- Design-weighted coverage of the whole 9,442 pool: **3.62%**.
- Expected candidates with direct coverage: **~342**.
- Expected confirmed at the observed rate: **~89** (range **58–135**).
- The sonar subset was selected *because* it had coverage; the random pool
  mostly does not.

### Ocean-only audit, 2026-12-10

The original sample was 1,242 land / 258 ocean. Land cannot have sonar, so we
re-ran the full design on the 1,701-candidate ocean pool with 1,500 samples.

| Quantity | Value |
|---|---:|
| Ocean population | 1,701 |
| Sample | 1,500 |
| Direct NCEI measurements | 264 (17.6%) |
| Legacy rule, confirmed | 54 |
| Legacy precision | 20.5% (95% CI 16.0–25.7) |
| Radius-aware rule, confirmed | 42 |
| Radius-aware precision | 15.9% (95% CI 12.0–20.8) |
| Expected directly verifiable | ~48 (range 36–62) |

The radius-aware rule is `max(2 km, 3.6·H) + 2.6 km`. The 2.6 km term is one
detection kernel (sigma = 1.4 arcmin). The literal geometric rule alone gives
8.0% and rejects real edifices.

The earlier 258-sample estimate (22.5% coverage, ~99 confirmed) used a smaller
ocean subset and a permissive offset rule. The 1,500-sample run supersedes it.
The ~89 whole-pool headline is retired.

Reproduce:

```bash
PYTHONPATH=src .venv/bin/python -m server.audit_ocean_1500 --n 1500 --workers 6
```

### Comparison with the 30% sonar-subset rate

| Estimate | Rate | Interval |
|---|---:|---:|
| Sonar subset (previous) | 30.0% | 28.5–31.4% |
| Random audit, direct NCEI | **26.8%** | 17.0–39.6% |
| Difference | **−3.2 pp** | CI includes 30% |

The point estimate is close to the sonar-subset rate, and the wider 1,500
sample now gives a usable interval. The 30% number is not statistically rejected.

The remaining issue is **coverage**, not the classifier: only ~3.6% of the
non-sonar pool has direct NCEI data. Applying 30% to all 9,442 candidates gives
`2,828`, a number that assumes sonar coverage where none exists.

**Defensible statement:**

> Fifteen of 56 randomly audited candidates with direct NCEI coverage were real
> edifices (26.8%; Wilson 95% CI 17.0–39.6%). Direct coverage exists for only
> ~3.6% of the non-sonar pool, so the expected number of directly verifiable
> confirmed candidates is **~89** (range ~58–135), not ~2,828.

The 9,442 remain useful as a **survey-targeting pool**, not a verified census.

## Why 1,000 is still not supported

The 1,500 audit improved the precision estimate but did not change the coverage
constraint. To confirm 1,000 seamounts at ~27% precision, you would need direct
sonar for roughly **3,700 candidates**; only about **342** have it.

## Files

| File | Content |
|---|---|
| `data/candidates/random_audit_sample.csv` | 1,500-row random sample |
| `data/candidates/random_audit_strata.csv` | per-stratum counts and outcomes |
| `data/candidates/audit_b_census.csv` | all 15 Tier-B candidates |
| `data/candidates/audit_context.csv` | catalog/sediment/plate context |
| `data/candidates/audit_survivors.csv` | the five clean direct-sonar survivors |
| `data/candidates/random_audit_summary.json` | Tier-C audit summary |
| `data/candidates/random_audit_combined.json` | combined C + B result |
| `server/random_audit.py` | reproducible audit |
| `server/audit_b.py` | Tier-B census helper |
| `server/audit_combine.py` | combined estimator |

Reproduce:

```bash
PYTHONPATH=src .venv/bin/python -m server.random_audit --n 1500 --workers 8
PYTHONPATH=src .venv/bin/python -m server.audit_b
PYTHONPATH=src .venv/bin/python -m server.audit_combine
```

## Caveats

- Direct NCEI mosaic coverage only; a ship may have passed without contributing
  to the mosaic.
- No GMRT-only measurement survived in the clean set; GMRT remains a
  predicted-bathymetry fallback.
- The audit measures edifice shape, not geological origin.
- The 15 strict finalists were not part of the random pool; they remain the
  expert-review set.
