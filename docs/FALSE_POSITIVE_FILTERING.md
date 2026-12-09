# False-Positive Filtering — Literature Review and Decision Tree

**Purpose:** make every rejection in the seamount scanner explainable, testable,
and traceable to the peer-reviewed literature. This document is the reference
for the `filters` module, the `/v1/filters` endpoint, and the filter funnel in
the live console.

---

## 1. Executive summary

Satellite-gravity seamount detection has a **regional false-positive problem**,
not a single global noise problem. The same VGG amplitude that is a seamount in
the South Pacific can be an abyssal hill, a fracture-zone ridge, a spreading-ridge
flank, a trench outer rise, or a forearc ridge somewhere else. The literature is
consistent on three points:

1. **Shape alone is not enough.** Wessel (2001) used a 30 Eötvös noise limit and
   imposed circular symmetry; that misses elliptical seamounts and still admits
   linear tectonic fabric. Kim & Wessel (2011) replaced the circular assumption
   with an elliptical polynomial inversion, but still needed a 2,000 m depth
   exclusion zone and continental-margin screening.
2. **The hardest false positives are tectonic, not random.** Valentine et al.
   (2013) found that most remaining false positives come from **abyssal hills,
   ridges flanking fracture zones, and spreading-ridge topography**. Wang & Watts
   (2026) found false positives concentrate at **plate boundaries and continental
   margins** where the oceanic-crust mask fails, including bend faults and
   forearcs.
3. **Morphological post-processing works, but it trades recall for precision.**
   Bi et al. (2026) show that an elliptical Gaussian fit, with R² ≥ 0.5, a
   dominant centre peak, and axis ratio σ_min/σ_max ≥ 0.3, improves F1 from 0.86
   to 0.90 and accuracy from 0.78 to 0.83 at IoU 0.7. It filters ridges, noise,
   and multi-peak fragments — but it can also reject real irregular edifices.

The scanner therefore uses a **staged funnel**:

```
VGG components
  → amplitude / area
  → ellipse shape (aspect, circularity, Jaccard)
  → linear-fabric test (structure tensor)
  → elliptical-Gaussian fit (R², centre fraction, axis ratio)
  → chain-alignment test
  → real SIO/KW catalog dedup
  → confidence score
  → emitted candidate
```

Every stage records a reason. The live console shows the counts, and
`/v1/filters` returns the rule text and counters.

---

## 2. Literature evidence table

| Source | What it establishes | Threshold / result used here |
|---|---|---|
| **Wessel (2001)**, JGR 106, 19,431–19,441 | Global seamount characterization from gridded Geosat/ERS-1; 30 Eötvös noise limit; circular-symmetry assumption | 30 E noise floor is the legacy baseline; 12 E is the SWOT-era 3σ value |
| **Wessel et al. (2010)**, *Oceanography* 23(1) | Review of the global census; notes the 30 E limit and that imposed circular symmetry is not optimal for elliptical seamounts | Motivates elliptical, not circular-only, fitting |
| **Kim & Wessel (2011)**, GJI 186, 615–631 | 24,643 potential seamounts; elliptical polynomial functions for partially overlapping VGG anomalies; 2,000 m depth criterion | `depth > 2000 m` exclusion + margin screening; elliptical model |
| **Gevorgian et al. (2023)**, ESS 10, e2022EA002331 | 43,454 catalog; visual picking explicitly **avoided fracture zones, transform faults, ridge axes, and see-saw propagators** | Tectonic-fabric gate is mandatory; 739 well-charted seamounts for shape calibration |
| **SDUST2026SM / Gao et al. (2026)**, ESSD preprint | 68,934 automatic candidates; 12 E threshold ≈3× 3.6–3.7 E background; contour area ≥ 50 km²; area error ≤ 10%; Jaccard ≥ 0.6; 2,000 m + 20 km exclusion; visual rejection of linear ridges/FZs | Direct source for amplitude, area, ellipse, Jaccard and depth thresholds |
| **Bi et al. (2026)**, JGR-MLC 3, e2025JH000848 | Weakly supervised global detection; elliptical Gaussian fit filters ridges/noise/multi-peak; retain R² ≥ 0.5, centre height > half maximum, σ_min/σ_max ≥ 0.3 | Gaussian morphology gate; we use R² ≥ 0.35 on noisier VGG and keep 0.5 as the calibration target |
| **Valentine et al. (2013)**, GRL 40, 3050–3054 | Autoencoder seamount detection; FPR 5.2% (Pacific) vs 33.7% (Atlantic); most remaining false positives are abyssal hills, FZ-flanking ridges, spreading-ridge topography | Regional FPR is highly variable; hard shape gates alone do not solve rough tectonic fabric |
| **Wang & Watts (2026)**, EPSL 696, 120368 | ML + directional gradients + morphological post-processing; precision >0.9 in test areas; false positives at plate boundaries/continental margins where the crust mask fails; bend faults and forearcs; FZ-aligned lineaments may include abyssal hills | Oceanic-crust mask, chain/lineament test, and forearc/margin flags |
| **Sandwell et al. (2014)**, Science 346, 65–67 | Abyssal hills have characteristic wavelengths of 2–12 km and become visible in VGG | Band-pass / structure-tensor scale; do not treat 2–12 km elongated fabric as a cone |
| **Yu et al. (2024)**, Science 386, 1251–1256 | SWOT VGG resolves ~450 m seamounts at ~3.5 km depth; abyssal hills are the dominant confounder | 450 m is a best-case limit; depth-adaptive threshold and shape context required |
| **Sandwell et al. (2022)**, SYNBATH, ESS 9, e2021EA002069 | VGG underestimates height and overestimates base width when the edifice is sediment-covered; small seamounts < 2.5 km | Sediment correction and a sediment penalty; Gaussian shape prior σ = 2.4H |
| **Watts & Talwani (1974); Talwani (1978)** | Outer gravity high seaward of trenches; flexural outer rise | Trench-distance / outer-rise flag; positive anomaly parallel to trench is not a seamount |
| **Bengal Fan literature** (Curray et al. 1982; Ramana et al. 2001) | Bengal Fan sediment thickness 5–15 km, locally ~21 km; buried ridges can produce negative or muted gravity anomalies | Thick-sediment penalty; require bathymetric relief and review |

**Reading the evidence correctly:** the literature does **not** support a single
global amplitude threshold. Wessel’s 30 E was appropriate for 1990s Geosat/ERS-1;
SWOT VGG supports 12 E in quiet deep ocean, but rough tectonic provinces (North
Atlantic, fracture zones, ridge flanks) still produce high FPR at that threshold.
The filter must be **staged, regional, and explainable**.

---

## 3. False-positive taxonomy

| Class | Geophysical signature | Where it bites | Hard filter | Soft flag / residual risk |
|---|---|---|---|---|
| **Abyssal hills** | Elongated, parallel to spreading fabric; 2–12 km wavelength; low amplitude | Fast-spreading Pacific, Indian Ocean | Aspect > 2.5; structure-tensor coherence > 0.70 with aspect > 1.8; Gaussian R² | A single large abyssal hill can mimic a small seamount; flag `linear_fabric` |
| **Fracture-zone ridges** | Long linear ridge/trough pair; high coherence; often >100 km | All basins; Atlantic especially | Elongation, coherence, chain test (≥4 aligned) | Seamounts can align along FZs; don’t reject every chain |
| **Spreading-ridge topography** | Axial ridge, volcanic ridges, overlapping spreading centers | Mid-ocean ridges | Linearity + distance to ridge (when mask available) | Ridge-flank cones are real; regional mask must be careful |
| **Trench outer rise / bend faults** | Broad positive gravity high seaward of trench; horst-graben; parallel to trench | Circum-Pacific, Tonga, Mariana, Peru–Chile | Distance-to-trench flag; elongation; crust-mask | A real seamount can sit on the outer rise; flag, don’t auto-delete |
| **Forearc ridges / subducted seamounts** | Ridge between trench and arc; possible subducted top | Tonga, Japan, Marianas | Forearc mask; low relief; review | Hard to distinguish from real forearc volcanism; review |
| **Continental margins** | Crustal thickness/density contrast, isostasy, sediment | Argentine shelf, Norway, New Zealand, Japan | Continental-crust mask / distance to shelf; TID direct | Mask errors create false positives (Wang & Watts 2026) |
| **Sediment fans** | Thick sediment (5–21 km); gravity from sediment load/density; buried ridge may be negative | Bengal, Amazon, Mississippi, Congo, Indus, Niger, Nile | GlobSed > 2 km penalty; require closed bathymetric relief; review | A buried seamount can still exist; sediment correction is uncertain |
| **Guyots / flat tops** | Flat summit; Gaussian model overestimates height; centre may not be a peak | Emperor, Shatsky, Pacific guyots | Flatness / centre-fraction; Gaussian R²; review | A guyot is still a seamount; do not reject solely for flatness |
| **Multi-peak complexes** | Two or more summits; single Gaussian poor fit | Seamount chains, ridges | Watershed; Gaussian R²; centre fraction | Splitting can double-count; merge by distance |
| **Noise / short-wavelength artifacts** | Speckle, track edges, diamond gaps | SWOT gaps, high latitude, Gulf Stream | 12 E ≈3σ; local MAD; Gaussian smoothing; filter | Lower thresholds increase false positives rapidly |
| **Catalog duplicates** | Same feature already in SIO/KW/SDUST | Global | Real catalog match within scaled radius + height ratio | Coordinate offsets; height errors can miss a match |
| **Land / shallow / ice** | 0–2,000 m depth; ice drafts | Margins, polar seas | Depth mask; latitude; TID 46 | Sea ice and ice drafts can mimic relief |
| **Volcanic ridges / aseismic ridges** | Linear, high amplitude, long | Walvis, Ninetyeast, Shatsky | Coherence, aspect, chain | Some are seamount chains; review |

---

## 4. Decision tree

```mermaid
flowchart TD
  A[VGG component] --> B{Amplitude >= 12 E?}
  B -- no --> R1[reject: low_amplitude]
  B -- yes --> C{Closed contour area >= 30 km²?}
  C -- no --> R2[reject: small_area]
  C -- yes --> D{Aspect <= 2.5 and circularity >= 0.35 and Jaccard >= 0.60?}
  D -- no --> R3[reject: elongated / low_circularity / low_jaccard]
  D -- yes --> E{Structure-tensor coherence <= 0.70 OR aspect <= 1.8?}
  E -- no --> R4[reject: linear_fabric]
  E -- yes --> F{Gaussian R² >= 0.35 and centre fraction >= 0.45 and axis ratio >= 0.30?}
  F -- no --> R5[reject: poor_gaussian_fit / off_center_peak]
  F -- yes --> G{Aligned chain >= 4 members within 60 km / 15°?}
  G -- yes --> R6[reject: aligned_chain]
  G -- no --> H{Matches SIO/KW catalog within scaled radius and height ratio 0.5-2.0?}
  H -- yes --> R7[reject: known_catalog]
  H -- no --> H2{Public sonar/TID coverage >= 5%?}
  H2 -- yes --> R7b[reject: sonar_covered / direct_tid]
  H2 -- no --> I{Confidence >= 0.50?}
  I -- no --> R8[reject: low_confidence]
  I -- yes --> J{Public-feed throttle?}
  J -- yes --> R9[queue: sampled_out]
  J -- no --> K[emit: candidate / high confidence]
```

**Hard vs soft:**

- **Hard rejects:** low amplitude, small area, bad ellipse, linear fabric,
  bad Gaussian fit, long aligned chain, catalog match.
- **Soft flags:** chain membership (if <4), sediment >1 km, TID 42/43, |lat| >62°,
  outer-rise/forearc context, sonar proximity. These lower confidence or send to
  review; they do not silently delete the candidate.
- **Pending hard masks:** GEBCO TID 10–17, public multibeam coverage, continental
  crust mask, trench/ridge distance, real sediment thickness. The scanner reports
  `not checked` until these are staged.

---

## 5. Threshold rationale

| Threshold | Value | Why |
|---|---|---|
| VGG amplitude | **12 E** | SDUST2026SM: ≈3× the 3.6–3.7 E background. Wessel 2001 used 30 E on older altimetry; SWOT supports 12 E in quiet deep ocean. |
| Min contour area | **30 km²** sub-km, **50 km²** standard | SDUST uses 50 km²; a 450 m seamount with σ = 2.4H has a 3σ area near 33 km², so 50 km² would exclude the target. |
| Aspect ratio | **≤ 2.5**, preferred ≤ 2.0 | Separates cones from ridges; BathyCat uses L/W < 2 for circular features; elongated tectonic ridges often > 2.5. |
| Circularity | **≥ 0.35** | Low-circularity contours are usually composite/irregular; keeps moderately elliptical seamounts. |
| Jaccard | **≥ 0.60** | SDUST2026SM; ensures the contour actually resembles the fitted ellipse. |
| Structure coherence | **> 0.70 with aspect > 1.8** | Structure tensor: 0 = radial cone, 1 = linear ridge. Requiring both coherence and aspect avoids rejecting a circular edifice in a weakly anisotropic background. |
| Gaussian R² | **≥ 0.35** (calibration target 0.50) | Bi et al. use 0.5 on bathymetry; VGG is noisier, so 0.35 is the working threshold. Raise to 0.5 after GEBCO is staged. |
| Centre fraction | **≥ 0.45** (literature 0.50) | Bi et al.: centre height must exceed half the maximum. Prevents off-centre shoulders. |
| Axis ratio | **≥ 0.30** (aspect ≤ 3.33) | Bi et al.; catches extremely elongated artifacts. |
| Chain | **≥ 4 members, 60 km, 15°** | A long aligned line is a fracture-zone/ridge-flank signature; a 2–3 member chain can be a real seamount chain. |
| Catalog match | scaled radius, height ratio 0.5–2.0 | SIO coordinates are VGG maxima, not summits; 5–15 km tolerance and height consistency avoid false “known” matches. |
| Sonar/TID | **≥5%** of the candidate circle covered by GMRT, NCEI, DCDB or CSB, or TID 10–17 at ≥1 of 5 points | Public sonar already saw the feature; reject for novelty, not existence. |
| Confidence | ranking signal (not calibrated) | Refit logistic: 0.35 ≈ 10% FPR, 0.50 ≈ 4% recall. The old hand score was uninformative (AUC 0.443). |

**Why not just raise the amplitude threshold?** Because depth matters. A 450 m
seamount at 3.5 km depth produces ~12 E; the same edifice at 5 km produces ~5 E.
Raising the global threshold to 20 E would silently lose the deepest half of the
target population. Shape and context must carry the burden.

---

## 6. Implementation map

| Rule | Code | API / UI |
|---|---|---|
| Amplitude, area, ellipse, Jaccard | `src/seamount_pipeline/detect.py` | `rejects` in scan; funnel |
| Structure tensor | `filters.structure_tensor_metrics` | `linear_reject`, `by_reason.linear_fabric` |
| Elliptical Gaussian fit | `filters.gaussian_fit_metrics` | `gaussian_reject`, `by_reason.poor_gaussian_fit` |
| Chain alignment | `filters.chain_flags` | `aligned_chain` |
| Catalog dedup | `server/catalog.py` + `SioCatalog.match` | `known_catalog`, `catalog_reject` |
| Sonar/TID | `server/verification.py` + GMRT/TID | `sonar_covered`, `direct_tid`, `sonar_reject` |
| Confidence | `src/seamount_pipeline/score.py` | `confidence_reject` |
| Funnel counts | `server/state.py` `filter_stats` | `/v1/metrics`, `/v1/filters`, UI funnel |
| Daily failure mining | `server/daily.py` `HYPOTHESES` | research memo, experiments |

The UI funnel is deliberately cumulative:

```
components → shape pass → morphology pass → catalog-novel → confidence pass → emitted
```

The reasons row underneath names the dominant rejection classes, so a user can
see immediately whether the scanner is fighting noise, shape, tectonic fabric,
catalog duplicates, or confidence.

---

## 7. Calibration and validation plan

### Positives

- 739 well-charted seamounts (`well_charted.nxybh`).
- SIO catalog entries with direct sonar confirmation.
- Foundation Seamounts multibeam.

### Negatives

- Hand-checked abyssal-hill patches from the East Pacific Rise.
- Fracture-zone ridges from the Atlantic and Indian Ocean.
- Trench outer rises / bend faults from Tonga, Mariana, Peru–Chile.
- Continental-margin and forearc patches.
- Random VGG peaks that fail the detector.

### Metrics

- **Recall** at H ≥ 450, 700, 1,000 m.
- **False-positive rate** by region (Pacific, Atlantic, Indian, polar).
- **Precision** of emitted candidates after human review.
- **Recall loss** from each hard gate (ablation study).
- **Calibration** (ECE) of the confidence score.

### Acceptance gates

| Gate | Target |
|---|---|
| Recall H ≥ 700 m | ≥ 80% |
| Recall H ≥ 450 m | ≥ 55% |
| Height MAE | ≤ 300 m |
| False-positive rate, Pacific | < 10% |
| False-positive rate, Atlantic | < 25% (literature baseline is much worse) |
| Novel-candidate precision after review | ≥ 70% |
| Filter ablation | each gate must show a measurable precision gain without a >10% recall loss |

**Ablation is mandatory.** Do not add a filter because it sounds geological.
Run it with and without on the labelled set; keep it only if the precision gain
is real and the recall loss is acceptable.

---

## 8. What not to do

- **Do not use a single global amplitude threshold.** Depth, latitude, sediment
  and tectonic province change the noise and the signal.
- **Do not impose circular symmetry.** Wessel (2001) did; elliptical seamounts
  are common, and Kim & Wessel (2011) moved to elliptical fitting.
- **Do not reject every chain.** Some seamount chains are real; use the chain
  flag as a hard reject only for long, high-aspect, similar-orientation lines.
- **Do not treat Gaussian R² as a truth label.** It is a shape-consistency test;
  a real irregular seamount can fail it. Send borderline cases to review.
- **Do not treat “no public sonar” as proof of no ship.** It means no public
  track in the staged coverage.
- **Do not use thick sediment as an automatic rejection.** A buried seamount can
  still be real; require relief and review.
- **Do not tune thresholds on the same data used to report precision.** Hold out
  regions and re-calibrate after every catalog/SWOT release.

---

## 8.1 Measured operating point (2026-12-05, catalog-corrected)

200 charted SIO/KW positives and 315 expected-negative province tiles. A
candidate within 10 km of an SIO/KW entry is excluded from the FP count; the
first pass missed this and overstated FP.

| Stage | Recall | FP tile rate |
|---|---:|---:|
| Detector (best peak within 0.25°) | 0.885 | — |
| Morphology (current profile) | 0.375 | 0.457 |
| + refit confidence 0.50 | 0.180 | **0.083** |
| + refit confidence 0.60 | 0.165 | **0.051** |

The morphology gates are a conjunction: `elongated` rejects the most positives,
but disabling it alone recovers only 3 points because the candidate then fails
linear fabric or R². R² is the strongest FP suppressor (+22 points when
disabled). Area removal is the next strongest (+9.5 points).

Verification coverage removes catalog/surveyed candidates, but the 40 residual
visual negatives are all novel, so coverage does not remove them. The 105-row
review found **65 catalog-known** contaminants; catalog matching, not sonar, is
the dominant filter.

The retrained logistic reaches **AUC 0.800** on 75 charted positives vs the 40
visual negatives, with 94.7% precision at 0.50 and 97.1% at 0.60. Probabilities
are still not calibrated (ECE 0.22); use the score as a rank.

---

## 9. References

1. Wessel, P. (2001). Global distribution of seamounts inferred from gridded Geosat/ERS-1 altimetry. *JGR Solid Earth*, 106(B9), 19431–19441. https://doi.org/10.1029/2000JB000083
2. Wessel, P., Sandwell, D. T., & Kim, S.-S. (2010). The global seamount census. *Oceanography*, 23(1), 24–33.
3. Kim, S.-S., & Wessel, P. (2011). New global seamount census from altimetry-derived gravity data. *GJI*, 186(2), 615–631. https://doi.org/10.1111/j.1365-246X.2011.05076.x
4. Gevorgian, J., Sandwell, D. T., Yu, Y., Kim, S.-S., & Wessel, P. (2023). Global distribution and morphology of small seamounts. *Earth and Space Science*, 10, e2022EA002331. https://doi.org/10.1029/2022EA002331
5. Gao, Y., Guo, J., Ya, S., Yu, D., Liu, X., & Hwang, C. (2026). SDUST2026SM: a global seamount catalog based on vertical gradient of gravity anomaly and bathymetric data. *ESSD Discussion*. https://doi.org/10.5194/essd-2026-860
6. Bi, Z., Wu, X., Xu, X., & Nakata, N. (2026). Global detection and morphological characterization of seamounts with weakly supervised deep learning. *JGR: Machine Learning and Computation*, 3(2), e2025JH000848. https://doi.org/10.1029/2025JH000848
7. Valentine, A. P., et al. (2013). Discovery and analysis of topographic features using learning algorithms: A seamount case study. *GRL*, 40, 3050–3054. https://doi.org/10.1002/grl.50615
8. Wang, Z., & Watts, A. B. (2026). Global seamount detection using machine learning. *EPSL*, 696, 120368. https://doi.org/10.1016/j.epsl.2026.120368
9. Sandwell, D. T., Müller, R. D., Smith, W. H. F., Garcia, E., & Francis, R. (2014). New global marine gravity model from CryoSat-2 and Jason-1 reveals buried tectonic structure. *Science*, 346(6205), 65–67. https://doi.org/10.1126/science.1258213
10. Yu, Y., Sandwell, D. T., & Dibarboure, G. (2024). Abyssal marine tectonics from the SWOT mission. *Science*, 386(6727), 1251–1256. https://doi.org/10.1126/science.ads4472
11. Sandwell, D. T., Goff, J. A., Gevorgian, J., Harper, H., Kim, S., Yu, Y., et al. (2022). Improved bathymetric prediction using geological information: SYNBATH. *Earth and Space Science*, 9, e2021EA002069. https://doi.org/10.1029/2021EA002069
12. Watts, A. B., & Talwani, M. (1974). Gravity anomalies seaward of deep-sea trenches and their tectonic implications. *GJI*, 36(1), 57–90.
13. Talwani, M. (1978). Analysis and geological interpretation of gravity data from GEOS-3 altimeter. NASA.
14. Curray, J. R., et al. (1982). Structure, tectonics, and geological history of the northeastern Indian Ocean. In *The Ocean Basins and Margins*.
15. Ramana, M. V., et al. (2001). 85°E Ridge and Bengal Fan sediment thickness. *Marine Geology*.
16. Hillier, J. K., & Watts, A. B. (2007). Global distribution of seamounts from ship-track bathymetry data. *GRL*, 34, L13304. https://doi.org/10.1029/2007GL029874
