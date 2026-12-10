# Final Status — 2026-12-08

## What is complete

| Area | State |
|---|---|
| Global gravity scan | **37,450** candidates processed |
| Catalog screen | **24,074** catalog-known / **13,376** unmapped |
| Sonar check | **3,934** candidates measured |
| Tier A | **132** multi-evidence review candidates |
| Tier B | **3,777** |
| Tier C | **9,467** |
| Strict finalists | **15** context-clean, direct-multibeam candidates |
| Credible pool | **222** (132 A + 90 credible B+) |
| Non-sonar audit pool | **9,442** |
| Dashboard | home globe, three layers, replay, audit strip, click popups |
| Tier-B raw queue | **500** candidates, **233** with an NCEI track within 15 km, **86** within 5 km |
| Tests | **36 passing** |
| MB-System | installed; **102** track leads processed, **20** sonar-confirmed, **10** context-clean survivors |
| Total review set | **35** (15 finalists + 5 audit + 1 EMODnet + 10 MB-System + 4 GA/NIWA) |
| Multi-physics targets | **33** strict ocean targets (from 1,701 ocean candidates) |

## Random audit — the defensible precision

The 30.0% rate from the sonar subset is **not a global rate**. The audit was
re-run on the ocean pool, because 83% of the original 9,442-row pool is land.

| Metric | Result |
|---|---:|
| Ocean population | 1,701 |
| Ocean sample | 1,500 |
| Direct NCEI measurements | **264 (17.6%)** |
| Legacy rule, confirmed | **54** |
| Legacy precision | **20.5%** (95% CI 16.0–25.7) |
| Radius-aware rule, confirmed | **42** |
| Radius-aware precision | **15.9%** (95% CI 12.0–20.8) |
| Expected directly verifiable | **~48** (range 36–62) |

The radius-aware rule is `max(2 km, 3.6·H) + 2.6 km`. The 2.6 km term is one
detection kernel. The literal geometric rule alone gives 8.0% and rejects real
edifices.

The non-sonar pool is 99.8% Tier C; the sonar subset is mostly Tier B. The
2,828 projection assumes sonar coverage where none exists and should not be
used. The earlier ~89 estimate used a land-diluted denominator and a permissive
8.9 km offset rule. Both are superseded. See
[`RANDOM_AUDIT.md`](RANDOM_AUDIT.md) and [`NEXT_STEPS.md`](NEXT_STEPS.md).

## New audit survivors

| Feature | Tier | Relief | Nearest GEBCO | SIO/SDUST | Sediment | Plate |
|---|---|---:|---:|---:|---:|---:|
| `sm-00f7478069cd` | B | 1,313 m | 271 km | 22.7 / 20.9 km | 100 m | 2,469 km |
| `sm-788038436498` | C | 1,087 m | 97 km | 62.1 km | 197 m | 3,519 km |
| `sm-633915477111` | C | 843 m | 443 km | 31.8 km | 99 m | 524 km |
| `sm-a06faa6692ee` | C | 723 m | 129 km | 33.6 km | 18 m | 358 km |
| `sm-3a115c98a489` | C | 487 m | 530 km | 24.4 km | 77 m | 519 km |

They are **expert-review candidates, not confirmed discoveries**. File:
`data/candidates/audit_survivors.csv`.

## Regional archives

Implemented and run: EMODnet, JAMSTEC DARWIN, USGS CMGP, NIWA multibeam,
Geoscience Australia, GNS names.

| Archive | Hits / 222 |
|---|---:|
| EMODnet high-resolution area | **4** |
| JAMSTEC DARWIN trackline | **55** |
| NIWA multibeam swath | **1** |
| USGS bathymetry footprint | **0** (no US candidates) |
| GA regional depth | **12** |
| GNS named feature | 140 |
| **Any sonar archive** | **68** |

### Pulled data

`data/regional/` contains:

- four EMODnet grids (~1.5 GB unpacked)
- YOKOSUKA track ObjectId 1878 (0.96 km from `sm-672e6f6de179`)
- YK13-05 cruise report
- `manifest.csv` with SHA-256 and source URLs

### First-pass EMODnet measurements

| Candidate | Grid | Result |
|---|---|---|
| `sm-cc1e6544d5b3` | Tyrrhenian Sea | **sonar edifice**: 1,023 m relief, 2.5 km offset, 29% valid |
| `sm-eb72ba773d39` | SantoriniArea | rejected: 406 m relief, peak 27.4 km off |
| `sm-7c8a465d99b7` | Alboran | no valid soundings within 15 km |
| `sm-6c7eafa09381` | Ischia | no valid negative soundings |

`sm-cc1e6544d5b3` is **not promoted**: GlobSed gives ~2,994 m sediment there,
so it may be a sediment-covered basement high. It goes to expert review.

### GA and NIWA measurements

The 12 GA and 1 NIWA matches were sampled on a 9×9 grid. **6** were
sonar-confirmed and **4** are context-clean:

| Feature | Relief | Offset | Catalog gap | Sediment | Plate |
|---|---:|---:|---:|---:|---:|
| `sm-ac0f11cffc44` | 444 m | 3.3 km | 109 km | 618 m | 155 km |
| `sm-88a29cc448ae` | 401 m | 2.7 km | 72 km | 474 m | 1,562 km |
| `sm-d450c5742d57` | 381 m | 3.3 km | 43 km | 390 m | 478 km |
| `sm-ec8f5a2fa42c` | 329 m | 5.7 km | 32 km | 317 m | 480 km |

## Global multi-physics screen

Applied VGG_34, GlobSed, plate-boundary and EMAG2v3 masks to the full pool.

**Critical correction:** 7,741 of the 9,442 “non-sonar” rows are land/above sea
level; the real ocean pool is **1,701**.

| Ocean filter | Passing |
|---|---:|
| VGG_34 | 1,312 |
| GlobSed <500 m | 847 |
| Plate >50 km | 1,605 |
| EMAG2v3 ≥15 nT | 343 |
| **All four** | **100** |
| + depth/land/gap filters | **33** |

Strict target list: `data/candidates/unmapped_targets_strict.csv`.
The requested 1,000–3,000 cannot exist inside a 1,701-candidate ocean pool.
See `docs/GLOBAL_GEOPHYSICS.md`.

## MB-System batch

Native MB-System **5.8.3beta33** was installed via the `dwcaress/mbsystem`
Homebrew tap. The batch processed **102** high-value Tier-B track leads:

| Outcome | Count |
|---|---:|
| Sonar-confirmed edifice | **20** |
| Rejected shape | **18** |
| No data | **64** |
| Error / unavailable | **0** |

**10 confirmed candidates are catalog-clean and low-sediment**:

| Feature | Relief | Offset | Catalog gap | Sediment | Plate |
|---|---:|---:|---:|---:|---:|
| `sm-014cdc537457` | 1,059 m | 2.8 km | 39 km | 191 m | 1,704 km |
| `sm-7a5496c09623` | 943 m | 5.6 km | 31 km | 24 m | 409 km |
| `sm-fb599d0b07f0` | 903 m | 3.1 km | 27 km | 55 m | 238 km |
| `sm-5256dedbc775` | 826 m | 1.6 km | 49 km | 120 m | 2,191 km |
| `sm-10dff36a221f` | 734 m | 1.4 km | 33 km | 136 m | 97 km |
| `sm-d21bc6ecca14` | 607 m | 7.9 km | 28 km | 137 m | 387 km |
| `sm-d684b7f4842f` | 606 m | 2.4 km | 37 km | 53 m | 116 km |
| `sm-520b56d12146` | 587 m | 5.5 km | 41 km | 97 m | 1,259 km |
| `sm-70ecc35d9d68` | 523 m | 2.6 km | 45 km | 195 m | 68 km |
| `sm-4f96f9803749` | 403 m | 4.5 km | 39 km | 137 m | 63 km |

The other 10 confirmed shapes failed context: GEBCO name <50 km, sediment
>1,000 m, or plate boundary <50 km. All are **expert-review candidates, not
confirmed discoveries**. See `docs/MB_SYSTEM.md`.

## What is not done

- **No candidate is an expert-confirmed discovery.** The 15 finalists, the two
  audit survivors, and the Tyrrhenian EMODnet candidate are review candidates.
- **MB-System covers 102 of the 233 close-track candidates.** The remaining 131
  track leads still need processing. The batch hit 20 sonar-confirmed shapes and
  10 context-clean survivors; it did not find anything close to 1,000 new
  seamounts.
- **JAMSTEC raw MBES is not pulled.** The DARWIN host `192.244.228.101` is
  unreachable on ports 21/22/80/443; NCEI has no 2013 YOKOSUKA survey. The
  Pacific transit cruise ID is not exposed.
- **The ocean audit now has 264 direct measurements**, giving a 12.0–20.8%
  interval under the radius-aware rule. A larger sample is no longer the
  bottleneck; coverage is.
- **No true SWOT ascending/descending split.** VGG_34 is the independent
  altimetry cross-check.

## Final claim guidance

Use:

> The pipeline narrows 37,450 gravity candidates to a 222-candidate credible
> pool. A random audit of the 1,701-candidate ocean pool (1,500 samples, 264
> with direct NCEI data) gives 15.9% precision under a radius-aware offset rule
> (95% CI 12.0–20.8%), implying ~48 directly verifiable confirmed candidates,
> not 2,828. A targeted MB-System batch then processed 102 high-value track
> leads and found 20 sonar-confirmed shapes, of which 10 are catalog-clean and
> low-sediment review candidates.

Do not use:

- “2,828 verified seamounts”
- “15 confirmed discoveries”
- “99% confirmation”

## Where to look

| File | Content |
|---|---|
| `README.md` | project overview, endpoints, layer/audit summary |
| `docs/PIPELINE.md` | pipeline commands and current state |
| `docs/SONAR_VERIFICATION.md` | methodology and 15 finalists |
| `docs/REVIEW_PACKET.md` | Tier-A review packet |
| `docs/RANDOM_AUDIT.md` | audit design, results, survivors |
| `docs/REGIONAL_ARCHIVES.md` | archive adapters and pulled data |
| `docs/MB_SYSTEM.md` | MB-System install, 90-lead batch, JAMSTEC block |
| `data/candidates/` | all review, audit, regional, and finalist CSVs |
| `data/pipeline.sqlite3` | authoritative candidate/evidence state |
| `data/regional/` | downloaded EMODnet/JAMSTEC data + manifest |
