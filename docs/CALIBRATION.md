# Calibration Note — First Ablation (2026-12-05)

> **Superseded in part by [`docs/EXPERIMENTS.md`](EXPERIMENTS.md).** The 63%
> detection rate below used nearest-candidate matching; the second pass uses
> best-peak matching and gets **88.5%** detection and **37.5%** end-to-end
> filter recall. After removing catalog-known contaminants the refit score has
> AUC 0.668 (ECE 0.124) on the province set and **AUC 0.800** on the 105-row
> review; the useful thresholds are **0.50–0.60**, not 0.35. Height MAE is
> ~575 m on 200 charted positives; ETOPO base depth (580 m) barely beats the
> 4,000 m prior (616 m), so the error is in the width/profile fit.

This is the first pass at the ablation the false-positive review demands. It is
**not** the final calibration: the 739 well-charted SYNBATH file is not exposed
on the SIO HTTP tree and the Zenodo archive is blocked in this environment, so
the positive set is a proxy.

## What was run

- **Positives:** 100 randomly sampled **charted SIO/KW entries** (heights
  450–2,500 m). Proxy for the 739 well-charted set.
- **Method:** extract a 2° VGG tile around each label, run the detector, match a
  candidate within 0.25°, apply the shape/morphology filters, invert height with
  the 4,000 m depth prior, score confidence.
- **Negatives:** live `/v1/filters` gate counters from the scanner (no
  independent negative confidence labels yet).

Reproduce:

```bash
PYTHONPATH=src .venv/bin/python -m server.calibrate --n 100
# writes data/research/calibration.json
```

## Results

| Metric | Result |
|---|---:|
| Sampled charted positives | 100 |
| Detected | 63 |
| Detection rate | **63%** |
| Shape pass | 63 |
| Morphology pass | **42%** |
| Confidence ≥ 0.50 | 42 |
| Height MAE | **530.8 m** |
| Height P90 | **1,012.3 m** |
| Confidence P05 | **0.942** |
| Confidence median | **0.982** |

Reject reasons on positives: `offset` 37, `poor_gaussian_fit` 13,
`linear_fabric` 8.

Live negative gate counts at the time: `small_area` 615, `elongated` 254,
`poor_gaussian_fit` 52, `linear_fabric` 40, `low_circularity` 12, plus
catalog/sonar/throttle classes.

## What this means

1. **The 0.50 confidence threshold is not binding.** Every positive that passed
   morphology scored above 0.94. The confidence stage currently rejects zero.
   It is a ranking signal, not a calibrated probability.
2. **The morphology gate is too aggressive for charted positives.** 42% pass;
   the main reject is `poor_gaussian_fit`. The 0.35 R² threshold may be too high
   for VGG patches around real, irregular edifices, or the candidate sigma/aspect
   from the detector is too rough for the Gaussian fit. Try 0.25 and re-run.
3. **Detection misses 37% of charted features.** Some are at the 0.25° matching
   tolerance (`offset`); some are weak/small; some may be catalog coordinates
   that are not the actual VGG peak. The 739 well-charted set is needed to
   separate detector recall from catalog-coordinate error.
4. **Height MAE is 531 m, above the 300 m target.** The 4,000 m constant depth
   prior and the detector-derived sigma are not enough. Stage GEBCO and fit the
   full profile before trusting heights.
5. **The negative side is still incomplete.** We have gate rejection counts, not
   independent negative confidence labels. The next ablation needs hand-checked
   negatives from abyssal hills, fracture zones, trench outer rises, and
   sediment fans.

## Recommended next pass

1. Obtain the **739 well-charted** `well_charted.nxybh` (SYNBATH archive) or the
   `smtdata_739.xlsx` from the SIO catalog; re-run the same script.
2. Build a **negative set** with coordinates and labels:
   - abyssal hills (East Pacific Rise),
   - fracture-zone ridges (Atlantic/Indian),
   - trench outer rises (Tonga, Mariana, Peru–Chile),
   - continental margins / forearcs,
   - sediment fans (Bengal, Amazon, Mississippi, Congo, Indus, Niger, Nile).
3. Ablate each gate one at a time and report:
   - recall change on positives,
   - false-positive reduction on negatives,
   - confidence calibration (ECE, Brier).
4. Try R² thresholds 0.25 / 0.35 / 0.50 and centre-fraction 0.35 / 0.45 / 0.50.
5. Recalibrate the confidence weights with the new labels; raise the publish
   threshold above 0.50 only after the negative distribution is known.
6. Stage GEBCO/TID depths and GlobSed, then re-measure height MAE.

**Bottom line:** the filter funnel is doing real work, but the first ablation
shows it is over-rejecting charted positives and that the 0.50 confidence
threshold is not meaningful yet. Do not tune the global thresholds on this proxy
set; get the 739 labels first.
