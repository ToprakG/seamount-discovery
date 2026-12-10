# Next Steps — Research Strategy, 2026-12-10

## Verdict

The project is scientifically sound but strategically mispositioned.

The data pipeline is current: SWOT_06 VGG (September 2026), GEBCO_2026, the
67,374-entry SDUST2026SM catalog, GlobSed, EMAG2v3, and a working MB-System
install. The audit design is correct. The honesty policy is correct.

The weak points are in the confirmation rule and in the story, not in the
detector:

1. The original audit drew 1,500 candidates from a pool that is 83% land.
   The ocean-only re-run (1,500 samples, 264 direct measurements) gives 17.6%
   coverage. Legacy precision is 20.5%; radius-aware precision is 15.9%. The
   expected directly verifiable count is ~48 (range 36–62). The earlier ~89 is
   retired.
2. The confirmation rule accepted a sonar peak up to 8.9 km from the gravity
   pick. A literal geometric limit is too strict (8.0%); adding one 2.6 km
   detection kernel gives 15.9%, which is the defensible number.
3. Six of the 35 review candidates have less than 500 m of relief. Altimetry
   VGG is effectively blind below about 700 m. These are sonar-detected
   features, not gravity discoveries, and must be labeled as such.
4. The 35-row review set has no builder script and an inconsistent schema:
   5 rows have no relief, 15 have no offset, and sediment reaches 2,994 m.
5. The MB-System batch processed 102 of 233 close-track leads, but 64 of the
   102 returned `no_data` and large surveys were skipped by design. The queue
   is not exhausted.

The strategic consequence: **detection is not the moat. Verification is.**
Global catalogs already contain 67,000+ altimetry-derived seamounts, and a
2026 ML study claims 28,434 features above 1 km. A small project cannot win by
finding more gravity bumps. It can win by telling the world which of those
bumps have real sonar, which are clean, and which are worth a ship.

## 1. What the audit actually says

### 1.1 The land dilution

The audit drew 1,500 candidates from the 9,442-row non-sonar pool before the
land mask was applied.

| Group | Sample | Measured | Confirmed | Coverage | Precision |
|---|---:|---:|---:|---:|---:|
| Land | 1,242 | 1 | 0 | 0.1% | — |
| Ocean | 258 | 58 | 15 | **22.5%** | **25.9%** |
| All | 1,500 | 59 | 15 | 3.9% | 25.4% |

The 3.6% figure is arithmetically correct for the whole pool and scientifically
misleading. Land cells cannot have sonar, so they inflate the denominator and
depress coverage.

**Executed, 2026-12-10.** The ocean-only audit (1,500 samples, 264 direct
measurements) gives:

| Quantity | Value |
|---|---:|
| Coverage | 17.6% |
| Legacy precision | 20.5% (95% CI 16.0–25.7) |
| Radius-aware precision | 15.9% (95% CI 12.0–20.8) |
| Expected directly verifiable | ~48 (range 36–62) |

The earlier 258-sample estimate (22.5% coverage, ~99 confirmed) was preliminary
and is superseded.

Reproduce with:

```bash
PYTHONPATH=src .venv/bin/python -m server.audit_ocean_1500 --n 1500 --workers 6
```

Output: `data/candidates/audit_ocean_1500.json`.

### 1.2 The offset threshold

The confirmation rule accepts `peak_offset_deg <= 0.08` (8.9 km). The patch is
0.30° wide, so 8.9 km is more than half the patch radius.

| Offset limit | km | Confirmed | Precision | Wilson 95% |
|---:|---:|---:|---:|---|
| 0.02° | 2.2 | 2/58 | 3.4% | 1.0–11.7% |
| 0.03° | 3.3 | 8/58 | 13.8% | 7.2–24.9% |
| 0.04° | 4.4 | 10/58 | 17.2% | 9.6–28.9% |
| 0.05° | 5.6 | 10/58 | 17.2% | 9.6–28.9% |
| 0.06° | 6.7 | 11/58 | 19.0% | 10.9–30.9% |
| 0.08° | 8.9 | 15/58 | 25.9% | 16.4–38.4% |

The gravity anomaly for a Gaussian edifice peaks near `r = sqrt(2) * sigma`,
and `sigma = 2.4 * H`. For H = 500 m the expected offset is about 1.7 km; for
H = 1,200 m it is about 4.1 km. A fixed 8.9 km limit is too wide for small
edifices.

**Executed, 2026-12-10.** The literal rule is too strict: it gives 8.0% and
rejects real edifices whose peaks differ by 3–5 km. Adding one 2.6 km detection
kernel gives 15.9% (95% CI 12.0–20.8), which is the recommended rule:

```text
offset_km <= max(2.0, 1.5 * 2.4 * H_km) + 2.6
```

Re-scoring the 152 sonar confirmations keeps 106 under the kernel rule (59
under the literal rule). Re-scoring the frozen 35-candidate review set keeps 29
and rejects 6. One new MB-System candidate (`sm-4a389fce62cb`) passes every
test and brings the working set to 36.

### 1.3 The relief floor

| Relief limit | Precision |
|---:|---:|
| ≥300 m | 25.9% |
| ≥500 m | 24.1% |
| ≥600 m | 20.7% |
| ≥800 m | 10.3% |

The drop above 800 m is expected: large edifices are already in catalogs, so
the remaining large candidates are more likely to be ridges or slope artefacts.
The real problem is the opposite end. The BathyCat study states that VGG cannot
detect features below about 700 m. Six review candidates are below 500 m.

**Action:** split the review set into two tracks:

- **Track A, gravity-anchored:** H ≥ 700 m and offset within the radius-aware
  limit. These are the discovery candidates.
- **Track B, sonar-detected:** relief < 700 m. These are real seafloor features
  found in sonar, but the gravity pick is weak. Label them "sonar-detected,
  gravity-weak" and do not count them in gravity precision.

### 1.4 The review set is not reproducible

`data/candidates/review_set_35.csv` is assembled by hand. It has 35 unique IDs
and five sources (15 finalists, 10 MB-System, 5 audit, 4 GA/NIWA, 1 EMODnet),
but the schema is not uniform:

- 5 rows have no relief value;
- 15 rows have no offset value;
- sediment ranges from 11 m to 2,994 m;
- the sonar provider and patch date are not recorded.

**Action:** write `server/build_review_set.py`. It joins the five source files,
normalizes the schema, records the provider and measurement date, and writes a
provenance manifest with a SHA-256 for each input. One command must rebuild the
packet.

### 1.5 MB-System stopped early

| Outcome | Count |
|---|---:|
| Sonar-confirmed | 20 |
| Rejected shape | 18 |
| No data | 64 |
| Processed | 102 |
| Remaining close-track leads | 131 |

The batch filtered to `file_count <= 50` and `max_surveys = 20`, so large
surveys were never attempted. The 64 `no_data` cases had a grid command that
returned no soundings in the 0.6° window. Likely causes: wrong MB-System format
detection, a datalist that parses but points at navigation-only files, or a
track that is near the candidate but outside the grid window.

At the observed 19.6% confirmation rate, the 131 remaining leads are worth
about **26 confirmed shapes and 13 clean candidates**. Recovering half of the
64 `no_data` cases adds about **6 more confirmations**.

**Action:** raise the limits, validate soundings with `mbinfo` before gridding,
try `mbdatalist`, and log the reason for every `no_data` case. This is the
highest-yield engineering work in the project.

## 2. Where the field is

### 2.1 Catalogs are dense

| Catalog | Count | Threshold | Note |
|---|---:|---|---|
| SDUST2026SM | 67,374 high-confidence (68,934 candidates) | ≥100 m | SWOT_04 VGGA + GEBCO_2025; 97.7% acceptance; 55% more than SIO 2023 |
| BathyCat | 125,514 features; 15,204 seamounts ≥1 km | >300 m prominence | GEBCO_2025; open code and GeoPackage |
| Kim & Wessel 2011 | 24,643 | ~1.5 km | 514 entries corrected in 2023 |
| Gevorgian et al. 2023 | 43,454 | ~1 km | SIO update |

The project already dedups against 69,770 entries (SDUST2026SM + SIO2023). That
is the right choice. It also means most new "finds" will be small, catalog-gap
features, not large uncharted mountains.

### 2.2 Gravity resolution is the ceiling

SWOT_06 uses three years of SWOT data and improves dynamic-topography removal,
but the final filter still has 0.5 gain at 16 km wavelength. SWOT gravity is
about 8 km resolution. A 1 km-tall seamount with a 4.8 km base radius is at the
edge of detectability; a 500 m feature is below it. Published tests found only
14 of 30 multibeam-confirmed small seamounts in altimetry.

**Implication:** claims below ~700 m must rest on sonar, not gravity. The
project already has the sonar; it needs to label the evidence correctly.

### 2.3 Machine learning is crowded

Wang & Watts (2026, EPSL) report 28,434 seamounts ≥1 km from an ML model on
GEBCO and VGG. Ziolkowski et al. (2025) report a U-Net with Dice 0.83 but weak
cross-regional generalization. Training a global detector is a losing race for
a solo project.

**Implication:** do not build a global CNN. The tractable ML contribution is a
small, reproducible model on the project's own 152 sonar-confirmed and 561
rejected patches, with spatial block cross-validation. Use it to rank, not to
claim.

### 2.4 Sonar access is scriptable

| Source | Access | Use |
|---|---|---|
| NOAA DCDB (CSB) | `s3://noaa-dcdb-bathymetry-pds`, no credentials | Crowdsourced tracks |
| NOAA BlueTopo / NBS | `s3://noaa-ocs-nationalbathymetry-pds` | US waters |
| GMRT | WMS and grid server | Global synthesis, may blend predicted depths |
| EMODnet | WCS and ERDDAP | Europe |
| NCEI MBBDB | Portal and ImageServer | Raw and processed multibeam |
| JAMSTEC | DARWIN blocked; NCEI has 37 surveys | NW Pacific |

**Implication:** coverage can be measured at scale from cloud buckets instead
of 0.3° patch requests. Build a 1 km coverage mask for the 1,701 ocean
candidates. The 22.5% NCEI-patch rate is probably an underestimate.

### 2.5 Publication is the credibility unlock

Zenodo gives a DOI with no affiliation. ESS Open Archive and EarthArXiv give a
free preprint with a DOI. JOSS fits a maintained tool. ESSD or Data in Brief
fit a catalog, but both demand a completeness argument the project cannot yet
make.

**Implication:** release the packet and the code on Zenodo, post a preprint,
and invite review. Do not wait for a journal.

## 3. The strategy: verify, don't detect

The project has three assets that the big catalogs do not:

1. **A sonar-verification pipeline.** 152 shapes with measured relief, 83 from
   direct NCEI multibeam, 39 shape-filtered, 14 visually clean.
2. **A coverage-conditioned audit.** A defensible precision estimate, once the
   ocean-domain correction is applied.
3. **A survey-target list.** 33 strict multi-physics targets and 131 unprocessed
   MB-System leads.

The next phase should convert those assets into a citable, expert-reviewed
catalog of verified unmapped edifices. Detection work is secondary.

## 4. Roadmap

### P0 — Fix the science you already have (1–2 weeks)

| Task | Output | Result |
|---|---|---|
| Ocean-only audit, n=1,500 | `audit_ocean_1500.json` | **Done:** 264 measured, 15.9% (12.0–20.8) |
| Radius-aware confirmation | `rescore_offset.csv`, `review_set_35_rescored.csv` | **Done:** 106/152 keep; 25/35 review keep, 5 reject, 5 unmeasured |
| Review-set builder | `review_packet.csv` + manifest | **Done:** 36 rows, 30 pass, 6 reject |
| Queue dedup + mosaic filter | `raw_queue_v2.csv` | **Done:** 131 removed, 44 mosaic, 173 targeted |
| MB-System `no_data` fix | Logged reasons, recovered leads | **Done:** 20 → 29 confirmed |
| Finish the 131-lead queue | Updated `mb_batch_results.csv` | **Partial:** large surveys need targeted pulls |

Exit criterion: a 45–50-row review packet with a uniform schema and a precision
estimate whose derivation a reviewer cannot break.

### P1 — Expand verification, not detection (3–6 weeks)

| Task | Output | Expected result |
|---|---|---|
| Cloud coverage mask | 1 km mask for 1,701 ocean rows | True coverage, not patch rate |
| Verify the 33 strict targets | Per-target sonar status | 5–10 confirmations |
| Process the 12 raw Tier-1 surveys | MB-System measurements | 3–6 confirmations |
| JAMSTEC workaround | NCEI MBBDB, R2R, J-DOSS, direct request | 5–10 leads |
| GMRT independence audit | Provider flag per candidate | Honest 83 vs 152 count |
| Zenodo release + preprint | DOI, citable packet | Expert-review invitations |

Exit criterion: 50–60 verified candidates, one DOI, one preprint, and a clear
split between direct-multibeam and GMRT-only evidence.

### P2 — Expert review and ship-time ask (2–3 months)

| Task | Output | Expected result |
|---|---|---|
| Recruit 2–3 marine geologists | Signed review notes | 20–30 candidates reviewed |
| Ship-time proposal | 33-target, 2–3 week plan | Submitted to SOI/NOAA/UNOLS |
| Transit-request letters | 1-day detours on existing cruises | Opportunistic confirmation |
| Verification-status layer | Public layer vs SDUST/BathyCat | Publishable data product |

Exit criterion: at least one funded or accepted survey opportunity, and a
reviewed subset that can be called expert-confirmed.

### P3 — Detection research, only if P0–P2 are done (3–6 months)

| Task | Output | Risk |
|---|---|---|
| SWOT VGGA 8 km re-detection | New candidate list in under-surveyed basins | Crowded; low novelty |
| ML ranker on 152+561 patches | Precision at fixed recall | Small labels; regional bias |
| Morphometry of Track B features | h/r and circularity at <700 m | Requires good sonar |

## 5. First ten actions

1. Run the ocean-only audit and publish the corrected number.
2. Implement the radius-aware offset rule and re-score the 152 confirmations.
3. Split Track A (gravity-anchored) and Track B (sonar-detected) in every table.
4. Write the review-set builder and regenerate the packet with provenance.
5. Diagnose the 64 MB-System `no_data` cases; log the reason for each.
6. Raise the batch limits and process the 131 remaining leads.
7. Build the 1 km sonar-coverage mask from NCEI, GMRT, CSB, and EMODnet.
8. Verify the 33 strict targets; process the 12 raw Tier-1 surveys.
9. Release the packet and code on Zenodo; post a preprint.
10. Send the packet to three marine geologists and one survey program.

## 6. Metrics and go/no-go

Track these every week:

| Metric | Current | Target (3 months) |
|---|---:|---:|
| Review candidates | 35 | 55 |
| Direct-multibeam confirmations | 83 | 110 |
| Audit precision (ocean domain) | 15.9% ± 4.4 pp | 15% ± 4 pp |
| Ocean coverage measured | 22.5% (patch) | ≥30% (mask) |
| Expert-reviewed candidates | 0 | 25 |
| DOI / preprint | 0 | 1 / 1 |
| Ship-time ask | 0 | 1 submitted |

Go/no-go after P0: if the ocean-only audit gives precision below 15%, stop
claiming discovery precision and pivot to a survey-targeting product. If it
holds near 25%, proceed to P1.

**Result, 2026-12-10:** 15.9% (95% CI 12.0–20.8). This is just above the 15%
threshold. Proceed to P1, but keep the claim at "about 48" and do not market a
higher number. The lower bound is 12%, so a survey-targeting product should be
developed in parallel, not as a fallback.

## 7. What not to do

- Do not claim 1,000+ discoveries. The ocean pool is 1,701 and coverage is the
  binding constraint.
- Do not treat GMRT as independent sonar. It can blend predicted bathymetry.
- Do not call a 300–500 m gravity pick a discovery. Label it sonar-detected.
- Do not train a global CNN against SIO, SDUST, and Oxford.
- Do not publish a review set without a builder script and a manifest hash.
- Do not send a ship-time proposal that asks to "find seamounts." Ask to verify
  33 named targets with coordinates and evidence.

## 8. Sources

Checked directly:

- Gao et al., SDUST2026SM, ESSD preprint, 2026:
  https://doi.org/10.5194/essd-2026-860
- Souche et al., BathyCat, Scientific Data 13:902, 2026:
  https://doi.org/10.1038/s41597-026-07241-z
- SIO SWOT_06 VGG README, 2026-09-15:
  https://topex.ucsd.edu/pub/global_grav_1min_SWOT/README_SWOT_06.txt
- SIO VGG V34.1 README:
  https://topex.ucsd.edu/pub/global_grav_1min/README_V34.txt

Literature leads to verify before citing:

- Yu, Sandwell & Dibarboure, Science 386, 2024 (SWOT marine tectonics).
- Wang & Watts, EPSL 696, 2026 (ML seamount inventory).
- Ziolkowski et al., Frontiers in Marine Science, 2025 (U-Net segmentation).
- Gevorgian et al., Earth and Space Science 10, 2023 (SIO catalog update).

Data endpoints:

- NOAA DCDB CSB: https://registry.opendata.aws/noaa-dcdb-bathymetry-pds/
- NOAA BlueTopo: https://registry.opendata.aws/noaa-bathymetry/
- GMRT: https://www.gmrt.org/
- EMODnet bathymetry: https://emodnet.ec.europa.eu/en/emodnet-bathymetry
- Seabed 2030: https://seabed2030.org/
- Zenodo: https://zenodo.org/
- ESS Open Archive: https://essopenarchive.org/
