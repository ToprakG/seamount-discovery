# Morning Report — 2026-12-06

## Full-ocean run

- 2,160 global 5° tiles + 144 polar tiles
- 36,885 raw candidates → 36,775 unique at 5 km
- 31,416 new candidates imported; pipeline total **37,203**

## Final pipeline state

| Metric | Count |
|---|---:|
| Candidates | 37,203 |
| Processed | 37,203 |
| Catalog-known | 23,849 |
| Sonar-checked | 3,934 |
| **Tier A** | **132** |
| Tier B | 3,762 |
| Tier C | 9,460 |

Tier A: **53 strong / 62 review / 17 deprioritize**. 53 NCEI-strong; 0/132 have a GEBCO name within 20 km.

Tier B+: **166 sonar-confirmed, clean-shape candidates** (27 NCEI, 139 GMRT) missing one multi-evidence signal.

## Top Tier A

| ID | Lat | Lon | Height | Gap | Relief | Provider |
|---|---:|---:|---:|---:|---:|---|
| sm-97954af2b0bf | 7.42 | -160.38 | 450 m | 22.8 km | 1276 m | ncei |
| sm-3c6f6f51028f | 44.92 | -55.02 | 1345 m | 231.3 km | 1302 m | ncei |
| sm-edbdf418f237 | 37.75 | 166.64 | 851 m | 22.1 km | 1163 m | gmrt |
| sm-4233cd9def4f | -61.82 | -55.39 | 450 m | 122.5 km | 1348 m | ncei |
| sm-84538e7a9dea | 44.97 | -54.96 | 1209 m | 231.8 km | 1101 m | ncei |
| sm-b0b44f8edb7c | -28.60 | -178.58 | 450 m | 51.6 km | 964 m | gmrt |
| sm-730865e12309 | -37.69 | 179.42 | 806 m | 54.3 km | 813 m | ncei |
| sm-304c20f9a698 | 12.17 | -177.48 | 450 m | 25.0 km | 749 m | ncei |
| sm-1b4fd7ff6b23 | 24.24 | -112.56 | 1125 m | 104.6 km | 835 m | ncei |
| sm-78e5aac552c4 | -15.56 | -134.41 | 450 m | 29.0 km | 1217 m | ncei |
| sm-b9d064bfc0ba | -32.20 | -144.95 | 1045 m | 46.3 km | 937 m | gmrt |
| sm-c172bb67c4a2 | -47.55 | -161.38 | 976 m | 36.3 km | 1205 m | ncei |

## Top NCEI Tier B+

| ID | Lat | Lon | Relief | Gap | TID | Magnetic |
|---|---:|---:|---:|---:|---:|---:|
| sm-e860f5966372 | 12.85 | 122.64 | 1405 m | 239.8 km | 0.8 | 40.2 nT |
| sm-8f54986f0c28 | 9.29 | -85.28 | 1131 m | 33.3 km | 1.0 | 48.3 nT |
| sm-3a7b2a25e6e2 | -11.18 | 94.98 | 1036 m | 40.0 km | 1.0 | 40.3 nT |
| sm-c0fd6923f850 | 11.41 | -36.31 | 918 m | 45.0 km | 1.0 | 48.9 nT |
| sm-04f8763e3bb4 | 10.50 | -88.18 | 900 m | 35.6 km | 0.0 | 69.5 nT |
| sm-450de23a78f8 | 16.18 | -42.41 | 896 m | 29.0 km | 0.0 | 62.1 nT |
| sm-204d91f48d23 | 32.02 | -142.86 | 863 m | 48.3 km | 0.2 | 142.0 nT |
| sm-167127cf2d04 | 4.79 | -126.33 | 861 m | 24.6 km | 1.0 | 41.3 nT |
| sm-c866eb0231dd | 20.33 | 124.47 | 858 m | 25.7 km | 1.0 | 35.9 nT |
| sm-672e6f6de179 | 15.39 | -100.57 | 818 m | 42.5 km | 1.0 | 41.8 nT |

**Tier A/B+ are expert-review sets, not confirmed discoveries.** GMRT may blend predicted bathymetry; 20 km gaps can be offset catalogue matches; margin/ridge settings need review.

## Final review: 23 survivors

Reviewed 53 strong Tier A + 27 NCEI Tier B+; **23** are clean, isolated, direct-multibeam edifices with a catalogue gap ≥20 km.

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

All 23 are NCEI multibeam (direct); 22/23 also have TID ≥0.2. No single-beam transit is required for a direct summit, but expert review is still recommended before calling them confirmed discoveries.

## Final context check: 15 highest-confidence candidates

23 direct-multibeam survivors → **15** after requiring intraplate setting, catalog-clear (≥30 km or height ratio outside 0.5–2.0), and no GEBCO name within 50 km.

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

The other 8 survivors are second-tier: 6 possible catalog offsets, 1 near the EPR, 1 transitional.

## Expanded review (2026-12-06)

Reviewed the 8 second-tier survivors + 166 Tier B+:

| Decision | Count |
|---|---:|
| credible | **90** |
| second tier | 66 |
| reject | 18 |

Credible: 13 NCEI, 77 GMRT. Combined review pool with the 15 strict finalists: **113**.

Raw tracks: 166 B+ checked; only 3 have an NCEI track within 15 km. Source probe: NOS 2, CSB line footprints 11, GA depth 5. CSB pointstore still empty; MB-System container unavailable on this host.

## Statistical verification (2026-12-06)

- Sonar subset precision: **1,158 / 3,866 = 30.0%** (95% CI 28.5–31.4%).
- Projection to 9,442 non-sonar candidates: **~2,828** (range ~2,691–2,965), selection-biased.
- Independent VGG_34 centre check: **213 / 222** pass (126/132 A, 87/90 B+).
- R²≥0.75: only **2 / 222**; the 15 finalists have R² 0.35–0.57. Use R² as ranking, not truth.
- GlobSed: 44 ≥500 m, 20 ≥1,000 m; 13 within 50 km of a plate boundary. Final 15: max sediment 386 m, 0 trench-adjacent, 14/15 VGG_34 centre.

## Home globe layers (2026-12-06)

- Three toggleable floating pills: **Verified 15** (gold), **Credible Pool 222** (cyan), **Unmapped Pool 9,442** (slate).
- `Simulate Live Scan` animates a 5° × 5° cyan box across the basins and drops a gold pin on each of the 15 finalists.
- Clicking any point opens the detail panel; verified shows direct-multibeam context, credible shows the VGG_34 cross-check, unmapped shows gravity-only status.
- Backing endpoint: `GET /v1/map/layers`.

## Independent random audit (2026-12-06)

- Population: 9,442 non-sonar, catalogue-clear candidates (15 B, 9,427 C).
- Design: 300 random Tier-C candidates, 23 ocean-basin × 30° latitude strata; all 15 Tier-B candidates censused.
- Direct NCEI coverage: 9 / 315 (2.86%); design-weighted population coverage **2.35%**.
- Direct NCEI measured: **9**; confirmed: **2**; true-positive rate **22.2%** (Wilson 95% CI **6.3–54.7%**).
- Tier C: 1 / 7 confirmed (14.3%); Tier B: 1 / 2 confirmed (50%).
- Expected candidates with direct coverage: **~222**; expected confirmed: **~32** (range 14–122).
- The 30.0% sonar-subset rate is not a global rate. The 2,828 projection is invalid because it ignores coverage and the Tier-B/Tier-C mix.

## Regional archives (2026-12-06)

- Implemented: EMODnet WFS, JAMSTEC DARWIN, USGS CMGP, NIWA multibeam swath coverage, Geoscience Australia, GNS names.
- 222 credible candidates: EMODnet **4**, JAMSTEC **55**, NIWA **1**, USGS **0** (no US candidates), GA depth **12**, GNS names **140**, any sonar archive **68**.
- One verified finalist, `sm-672e6f6de179` (15.389, -100.573), has a JAMSTEC trackline **1.0 km** away — highest-value regional lead.
- EMODnet leads: `sm-cc1e6544d5b3` 0.6 km, `sm-eb72ba773d39` 0.0 km, `sm-7c8a465d99b7` 0.9 km, `sm-6c7eafa09381` 2.3 km.
- New audit survivors (expert review required, not part of the 15):
  - `sm-00f7478069cd` (Tier B, -14.94, -137.54): NCEI relief 1,313 m, GEBCO 271 km, SIO 22.7 km, SDUST 20.9 km, sediment 100 m, plate 2,469 km.
  - `sm-3a115c98a489` (Tier C, -62.56, -142.71): NCEI relief 487 m, GEBCO 530 km, SIO 87.5 km, SDUST 24.4 km, sediment 77 m, plate 519 km.
- File: `data/candidates/audit_survivors.csv`.

## Regional data pulled (2026-12-07)

- 4 EMODnet high-resolution areas downloaded and unpacked to `data/regional/emodnet/` (~1.5 GB total).
  - `sm-7c8a465d99b7` → 181024-Alboran (32 m)
  - `sm-cc1e6544d5b3` → 201201-Tyrrhenian Sea (32 m)
  - `sm-6c7eafa09381` → CNR-02-04-Ischia_Procida_HR (256 m)
  - `sm-eb72ba773d39` → SantoriniArea (32 m)
- JAMSTEC YOKOSUKA track ObjectId 1878 (San Juan → Panama → Pacific → Yokosuka) downloaded; closest approach to `sm-672e6f6de179` is 0.96 km. YK13-05 cruise report downloaded. Exact Pacific transit cruise ID and raw MBES are not exposed; DARWIN host timed out.
- MB-System Docker image: 1.65 GB compressed, ~4–6 GB on disk, plus 3–10× raw scratch. Budget ~16 GB for this pull; ~79 GB free.
- Manifest: `data/regional/manifest.csv`; notes: `data/regional/README.md`.
- EMODnet first-pass measurement: `sm-cc1e6544d5b3` has **1,023 m sonar relief** (2.5 km offset, 29% valid) but ~2,994 m GlobSed — expert-review candidate, not a finalist. `sm-eb72ba773d39` rejected (peak 27.4 km off); Alboran and Ischia no valid soundings. File: `data/candidates/regional_measurements.csv`.

## Tier-B raw queue complete (2026-12-07)

- 500 Tier-B candidates queried; **233** have an NCEI multibeam track within 15 km, **86** within 5 km, **184** within 10 km.
- Output: `data/candidates/raw_survey_queue_b.csv`; resumable cache: `raw_survey_queue_b.jsonl`.
- These are track leads, not sonar confirmations; MB-System processing is still required.

## MB-System / JAMSTEC (2026-12-07)

- MB-System 5.8.3beta33 installed natively via Homebrew tap `dwcaress/mbsystem`.
- NCEI SOJN07MV (SeaBeam 2000, format 32) downloaded and processed for `sm-a00ffd8ed9dd`.
- Result: base -2,401 m, summit -1,592 m, **relief 809 m**, peak offset 5.1 km, 100% valid → **sonar edifice confirmed**. Context: Tier B, 68.6 km catalog gap, 1,512 m sediment; expert review only.
- JAMSTEC raw MBES blocked: `192.244.228.101` times out on 21/22/80/443; NCEI has no 2013 YOKOSUKA survey. Track + YK13-05 report are downloaded.

## MB-System batch (2026-12-08)

- Processed 102 high-value Tier-B track leads (nearest track ≤25 km, score ≥0.70, catalog gap ≥20 km).
- Outcomes: **20 sonar-confirmed**, 18 rejected shape, 64 no data, 0 error.
- **10 context-clean survivors** (catalog gap 27–49 km, sediment 24–195 m, plate 63–2,191 km):
  - `sm-014cdc537457` 1,059 m, `sm-7a5496c09623` 943 m, `sm-fb599d0b07f0` 903 m, `sm-5256dedbc775` 826 m, `sm-10dff36a221f` 734 m, `sm-d21bc6ecca14` 607 m, `sm-d684b7f4842f` 606 m, `sm-520b56d12146` 587 m, `sm-70ecc35d9d68` 523 m, `sm-4f96f9803749` 403 m.
- Files: `data/candidates/mb_batch_results.csv`, `mb_batch_context.csv`, `mb_system_survivors.csv`.
- JAMSTEC raw MBES still blocked at the network; no 2013 YOKOSUKA survey in NCEI.

## 1,500-candidate audit (2026-12-08)

- Tier-C random sample: **1,500** (3 Tier-B rows filtered out).
- Direct NCEI: **54** measured, **14** confirmed = **25.9%** (Wilson 95% CI 16.1–38.9%).
- Tier-B census: 2 measured, 1 confirmed = 50%.
- Combined: **15 / 56 = 26.8%** (95% CI 17.0–39.6%).
- Direct coverage: **3.62%**; expected covered **~342**; expected confirmed **~89** (range 58–135).
- 5 clean audit survivors: `sm-00f7478069cd`, `sm-788038436498`, `sm-633915477111`, `sm-a06faa6692ee`, `sm-3a115c98a489`.
- The 30% rate is now statistically consistent; the 2,828 projection still fails on coverage.

## GA/NIWA measurements (2026-12-08)

- 12 GA + 1 NIWA matches sampled on a 9×9 grid.
- 6 sonar-confirmed shapes; **4 clean survivors**: `sm-ac0f11cffc44` 444 m, `sm-88a29cc448ae` 401 m, `sm-d450c5742d57` 381 m, `sm-ec8f5a2fa42c` 329 m.
- NIWA `sm-730865e12309` has 750 m relief but sits 44 km from a plate boundary; rejected by the 50 km cut.

## Global multi-physics screen (2026-12-09)

- Applied VGG_34 + GlobSed + plate-boundary + EMAG2v3 to all 9,442 rows.
- **Critical correction:** 7,741 rows are land/above sea level in ETOPO 0.25°; only **1,701** are ocean.
- Ocean masks: VGG_34 **1,312**, GlobSed <500 m **847**, plate >50 km **1,605**, EMAG2v3 ≥15 nT **343**.
- Strict all-four intersection: **100** rows; after depth ≤−200 m, land >50 km and catalog gap >25 km: **33 strict targets**.
- Export: `data/candidates/unmapped_targets_strict.csv` (broad 100: `unmapped_targets_broad_100.csv`).
- The requested 2,000–3,000 clean or 800–1,400 multi-physics pool cannot exist inside a 1,701-candidate ocean population.
