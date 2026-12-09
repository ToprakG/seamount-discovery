# Confirmation Without Multibeam

A seamount does not require a multibeam swath to be confirmed. It requires a
**direct depth measurement** at the edifice. That can be multibeam, single-beam,
seismic, or a direct sounding — GEBCO TID classes 10–17. Independent geophysics
(magnetic, seismic) and morphology raise confidence further.

## Evidence ladder

| Tier | Evidence | Meaning |
|---|---|---|
| **A — confirmed** | Direct depth (multibeam/single-beam/seismic) showing the edifice, or a physical sample/ROV | 99%+ |
| **B — probable** | TID-direct cells + DEM relief + independent magnetic anomaly + catalog gap | Strong, needs expert review |
| **C — candidate** | Gravity only | Not a discovery |

The key is that TID 10–17 is not a multibeam-only flag. It includes single-beam,
seismic and other direct measurements. A cluster of direct TID cells over an
edifice is a direct sounding confirmation even when no swath is available.

## The 14 clean cones, re-scored

For each candidate we queried:

- **TID direct fraction** at five points (10–17 = direct).
- **DEM_global_mosaic** relief in a 0.6° patch.
- **EMAG2v3** magnetic peak-to-peak anomaly in a 0.6° patch.
- Catalog gap and the existing sonar relief.

### Seven with all three independent signals

| ID | Lat | Lon | TID direct | DEM relief | Magnetic P-T-P | Sonar |
|---|---:|---:|---:|---:|---:|---|
| `sm-b9d064bfc0ba` | -32.20 | -144.95 | 1.0 | 1,163 m | 140 nT | GMRT 937 m |
| `sm-8a9c95a6a837` | -25.02 | -174.35 | 0.6 | 882 m | 74 nT | NCEI 584 m |
| `sm-0df69a98b3be` | 39.33 | -135.88 | 1.0 | 920 m | 81 nT | NCEI 846 m |
| `sm-ea97fd3a42f9` | -60.30 | -96.20 | 1.0 | 782 m | 79 nT | GMRT 833 m |
| `sm-1c453f5506c3` | 47.62 | 172.24 | 1.0 | 856 m | 121 nT | NCEI 772 m |
| `sm-0fbabe299267` | -15.41 | 80.23 | 1.0 | 690 m | 233 nT | GMRT 610 m |
| `sm-47e8d7ab67f8` | 39.97 | 163.48 | 1.0 | 788 m | 122 nT | GMRT 552 m |

Seven more are **probable**: `sm-167127cf2d04`, `sm-2382b8b5030d`,
`sm-030bee78e784`, `sm-e8ca39d7ef26`, `sm-d3663cebd7e2`,
`sm-c133eaecef1f`, `sm-956527bd50fc`.

Full table: `data/candidates/nonsonar_evidence.csv`.

## What this buys

- The seven have **direct depth cells**, **a DEM edifice**, and **an independent
  magnetic anomaly**, plus a catalog gap ≥20 km and a clean sonar/DEM cone.
- That is materially stronger than gravity alone. It is the strongest statement
  possible without a dedicated multibeam survey.
- It is still not a 99% statistical claim: TID may be a single-beam point, the
  DEM can blend predicted bathymetry, and a magnetic anomaly can come from
  non-seamount crust. Expert review is the remaining step.

## What to do next

1. **Send the seven to expert review** with the DEM, magnetic, TID and sonar
   patches. This is a small, tractable review set.
2. **Extend the same tests to the 714 sonar-checkable candidates** (TID + DEM +
   EMAG2v3), then to the 5,785. Rank by multi-evidence score.
3. **Mine single-beam archives** (NOS hydro, CSB, GEBCO TID direct) for tracks
   crossing the probable tier. A single-beam transit is enough to move a
   candidate from probable to confirmed.
4. **Do not call gravity-only candidates discoveries.** They remain Tier C.
