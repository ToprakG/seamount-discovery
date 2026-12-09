# Tier-A Review Packet — 2026-12-06

The full-ocean run produced 37,203 candidates. After the shape audit, **132**
remain Tier A. This packet narrows them to a reviewable shortlist.

A second, larger set is **Tier B+**: 166 candidates with a clean sonar edifice
but one missing multi-evidence signal (27 NCEI, 139 GMRT). They are in
`data/candidates/tier_b_sonar.csv`.

> **2026-12-06 audit addition:** the independent random audit found two new
> direct-NCEI survivors outside the 15-finalist set:
> `sm-00f7478069cd` (Tier B, 1,313 m relief) and
> `sm-3a115c98a489` (Tier C, 487 m relief). They are in
> `data/candidates/audit_survivors.csv` and are **expert-review candidates,
> not confirmed discoveries**. See `docs/RANDOM_AUDIT.md`.
>
> The EMODnet Tyrrhenian grid adds one more review candidate:
> `sm-cc1e6544d5b3` (1,023 m relief, 2.5 km offset, 29% valid). It is
> sediment-covered (~2,994 m GlobSed), so it stays in expert review, not the
> verified 15. See `docs/REGIONAL_ARCHIVES.md`.
>
> MB-System batch adds **10 context-clean sonar survivors** (relief 403–1,059 m,
> catalog gaps 27–49 km, sediment 53–195 m, plate distances 63–2,191 km). Full
> table in `data/candidates/mb_system_survivors.csv` and `docs/MB_SYSTEM.md`.
>
> GA/NIWA grid sampling adds **4 more clean survivors** (329–444 m relief,
> 32–109 km catalog gaps, 317–618 m sediment). See `docs/REGIONAL_ARCHIVES.md`.

## What the audit did

Every Tier-A candidate was re-examined from its sonar patch:

- fetch the NCEI/GMRT patch,
- measure the shallow edifice component,
- require aspect ≤1.8, radius ≥1.5 km, peak offset ≤0.06°,
- flag shelf (base <1,000 m) and linear fabric,
- keep the catalogue gap ≥20 km.

The shape audit cut Tier A from **264 to 132** (132 demoted to B). Of the 132:

| Priority | Count | Meaning |
|---|---:|---|
| **strong** | **53** | NCEI, valid ≥30%, shape-clean, not shelf/linear |
| review | 62 | shape-clean but GMRT or partial coverage |
| deprioritize | 17 | shelf or linear-fabric setting |

## Visually clean examples

From the contact sheets, the clearest isolated cones include:

| ID | Lat | Lon | Relief | Base | Gap | Provider |
|---|---:|---:|---:|---:|---:|---|
| `sm-fde99d5f6ca2` | 29.78 | -55.10 | 1,908 m | 5,445 m | 40 km | NCEI |
| `sm-69823476ba90` | -7.33 | -108.09 | 992 m | 3,154 m | 38 km | NCEI |
| `sm-2de073b73e80` | 8.38 | -105.73 | 1,112 m | 3,312 m | 34 km | NCEI |
| `sm-d746467024b2` | 11.39 | -98.51 | 868 m | 3,877 m | 26 km | NCEI |
| `sm-16c692cc9006` | 25.25 | -140.32 | 820 m | 4,744 m | 52 km | NCEI |
| `sm-618cb4fd63f9` | 30.24 | -151.65 | 763 m | 5,220 m | 30 km | NCEI |

Full IDs and evidence are in `data/candidates/tier_a_review.csv`.

Cross-check: **0 / 132** Tier-A rows have a GEBCO undersea feature name within
20 km. The catalogue gap is not just a missing SIO/KW entry.

## Tier B+ (sonar-confirmed, one signal short)

| Provider | Count |
|---|---:|
| NCEI | 27 |
| GMRT | 139 |

The 27 NCEI rows are the next review tier after the 53 strong Tier A. The 139
GMRT rows need the GMRT source-ID caveat.

## Widened set (2026-12-06)

The 8 second-tier survivors and 166 Tier B+ rows were reviewed separately:
**90 credible**, 66 second tier, 18 reject. See
[`EXPANDED_REVIEW.md`](EXPANDED_REVIEW.md) and
`data/candidates/expanded_review.csv`. Combined review pool: **113**.

## What is still not true

- Tier A is **not** confirmed. It is the expert-review set.
- GMRT patches can include predicted bathymetry. The 53 NCEI-strong rows are the priority.
- A 20 km catalogue gap can still be a catalog offset; check names and regional gazetteers.
- Shelf/ridge settings can pass the numerical filters and fail a geologist’s eye.

## Files

- `data/candidates/tier_a_review.csv` — 132 rows with all evidence and flags
- `data/review/tier_a/sheet_1.png`, `sheet_2.png` — top 40 patches
- `data/candidates/tier_a.csv` — original 264-row export
- `data/pipeline.sqlite3` — evidence for every row
- `data/live.json` — live counts

## Review order

1. The 53 **strong** rows: NCEI, shape-clean, deep, isolated.
2. The 62 **review** rows: GMRT or partial coverage.
3. Ignore the 17 **deprioritize** rows unless a regional archive shows a deep edifice.

For each survivor: check GEBCO/regional names, confirm the sonar patch is not a
swath edge, and queue a single-beam transit if no direct summit sounding exists.


## Final visual review (80 rows)

Reviewed the 53 strong Tier A and 27 NCEI Tier B+ rows against their sonar patches.

| Decision | Count |
|---|---:|
| survivor — clean isolated cone | **23** |
| reject — swath edge, ridge, irregular, or shelf | 57 |

Direct-summit check: **23/23** are NCEI multibeam (direct); **22/23** also have TID ≥0.2 at the candidate. No survivor needs a single-beam transit to establish a direct summit, though an independent expert review is still recommended.

| ID | Lat | Lon | Relief | Base | Gap | TID |
|---|---:|---:|---:|---:|---:|---:|
| sm-fde99d5f6ca2 | 29.78 | -55.10 | 1908 m | 5445 m | 39.8 km | 1.0 |
| sm-74be59eea489 | 15.01 | -39.67 | 1155 m | 5268 m | 46.2 km | 0.6 |
| sm-2de073b73e80 | 8.38 | -105.73 | 1112 m | 3312 m | 34.4 km | 1.0 |
| sm-3a7b2a25e6e2 | -11.18 | 94.98 | 1036 m | 5223 m | 40.0 km | 1.0 |
| sm-69823476ba90 | -7.33 | -108.09 | 992 m | 3154 m | 38.3 km | 1.0 |
| sm-0fba3de1c34f | -1.07 | -166.26 | 967 m | 5374 m | 32.6 km | 0.6 |
| sm-d746467024b2 | 11.39 | -98.51 | 868 m | 3877 m | 26.3 km | 1.0 |
| sm-204d91f48d23 | 32.02 | -142.86 | 863 m | 5294 m | 48.3 km | 0.2 |
| sm-167127cf2d04 | 4.79 | -126.33 | 861 m | 4388 m | 24.6 km | 1.0 |
| sm-c866eb0231dd | 20.33 | 124.47 | 858 m | 5720 m | 25.7 km | 1.0 |
| sm-0df69a98b3be | 39.33 | -135.88 | 846 m | 4877 m | 21.0 km | 1.0 |
| sm-16c692cc9006 | 25.25 | -140.32 | 820 m | 4744 m | 52.1 km | 1.0 |
| sm-672e6f6de179 | 15.39 | -100.57 | 818 m | 3516 m | 42.5 km | 1.0 |
| sm-1838f395fdd6 | -0.68 | -9.88 | 804 m | 4092 m | 48.4 km | 1.0 |
| sm-cb9d84b7f921 | 9.48 | -154.07 | 800 m | 5105 m | 36.2 km | 0.8 |
| sm-ebb67ebd2637 | -1.03 | -99.54 | 774 m | 3300 m | 67.9 km | 0.8 |
| sm-1c453f5506c3 | 47.62 | 172.24 | 772 m | 5352 m | 72.9 km | 1.0 |
| sm-37ed2ca00450 | -27.91 | -123.98 | 721 m | 3660 m | 21.3 km | 1.0 |
| sm-eaa5a7f88632 | 2.24 | -91.13 | 715 m | 2290 m | 55.0 km | 0.0 |
| sm-098c0691389d | -34.75 | 32.25 | 694 m | 3321 m | 21.9 km | 1.0 |
| sm-20e01bad35cf | -28.30 | -73.40 | 656 m | 4155 m | 29.0 km | 0.8 |
| sm-5d1bf660187c | -24.50 | 177.09 | 634 m | 4443 m | 33.5 km | 1.0 |
| sm-c80353c11a5b | 29.91 | -118.72 | 564 m | 3450 m | 43.4 km | 0.6 |

CSV: `data/candidates/final_survivors.csv`.


## Context check: 23 → 15

The 23 survivors were checked against the nearest SDUST/SIO entry, GEBCO names and the PB2002 plate boundaries.

| Check | Result |
|---|---:|
| Intraplate (>100 km from a plate boundary) | 21 / 23 |
| Catalog clear (nearest ≥30 km or height ratio outside 0.5–2.0) | 17 / 23 |
| GEBCO name within 50 km | 0 / 23 |
| **Intraplate + catalog-clear + unnamed** | **15** |

| ID | Lat | Lon | Gravity height | Catalog gap | Plate distance |
|---|---:|---:|---:|---:|---:|
| sm-fde99d5f6ca2 | 29.78 | -55.10 | 450 m | 39.8 km | 1046.3 km |
| sm-2de073b73e80 | 8.38 | -105.73 | 450 m | 36.1 km | 162.3 km |
| sm-16c692cc9006 | 25.25 | -140.32 | 696 m | 52.1 km | 2062.2 km |
| sm-1c453f5506c3 | 47.62 | 172.24 | 450 m | 72.9 km | 444.1 km |
| sm-0df69a98b3be | 39.33 | -135.88 | 450 m | 21.0 km | 709.5 km |
| sm-5d1bf660187c | -24.50 | 177.09 | 671 m | 33.5 km | 360.1 km |
| sm-74be59eea489 | 15.01 | -39.67 | 1385 m | 46.2 km | 494.5 km |
| sm-0fba3de1c34f | -1.07 | -166.26 | 669 m | 32.6 km | 1695.5 km |
| sm-ebb67ebd2637 | -1.03 | -99.54 | 478 m | 67.9 km | 313.6 km |
| sm-c80353c11a5b | 29.91 | -118.72 | 450 m | 43.4 km | 426.6 km |
| sm-cb9d84b7f921 | 9.48 | -154.07 | 492 m | 36.2 km | 3413.5 km |
| sm-204d91f48d23 | 32.02 | -142.86 | 812 m | 48.3 km | 1652.8 km |
| sm-1838f395fdd6 | -0.68 | -9.88 | 450 m | 48.5 km | 290.2 km |
| sm-672e6f6de179 | 15.39 | -100.57 | 450 m | 43.5 km | 119.8 km |
| sm-3a7b2a25e6e2 | -11.18 | 94.98 | 879 m | 41.3 km | 907.3 km |

The other 8 survivors are not discarded: 6 are possible catalog offsets (21–30 km, height ratio 0.5–2.0), one is 31 km from the EPR, one is transitional at 52 km from a boundary. They are second-tier review rows.

CSV: `data/candidates/final_15.csv`.
