# Global Multi-Physics Screen — 2026-12-09

## Coordinate check first

All 100 broad targets have longitude in **−180…+180**, latitude in **−90…+90**,
and no 0–360 wrap mismatch. The coordinate convention is clean.

The visual/neighbour check exposed a different problem: the original Top 5
were **shallow coastal/ice-margin cells**, not remote peaks:

| Feature | Lat | Lon | Depth | Nearest land |
|---|---:|---:|---:|---:|
| `sm-887b7146cf87` | 64.33 | -75.77 | -7.6 m | 27.8 km |
| `sm-f69b10cea8e4` | 53.26 | -82.01 | -2.5 m | 16.6 km |
| `sm-33d96321b402` | 54.07 | -79.30 | -0.9 m | 16.3 km |
| `sm-aa1e047b31f7` | -66.49 | -65.82 | -32.4 m | 11.1 km |
| `sm-81c1000f809c` | 58.99 | -78.55 | -3.3 m | 14.3 km |

So the longitude fix was not the issue; the ranking needed a **depth and
land-distance filter**.

## Masks run on the full pool

Applied VGG_34, GlobSed v3, PB2002 plate boundaries and EMAG2v3 to all 9,442
rows.

**Critical correction:** 7,741 rows are land/above sea level. The real ocean
pool is **1,701**.

| Ocean filter | Passing |
|---|---:|
| VGG_34 | **1,312** |
| GlobSed < 500 m | **847** |
| Plate boundary > 50 km | **1,605** |
| EMAG2v3 ≥ 15 nT | **343** |
| **All four** | **100** |
| + depth ≤ −200 m | **84** |
| + nearest land > 50 km | **84** |
| + catalog gap > 25 km | **33 strict targets** |

## Top 10 strict targets

All have depth ≤ −200 m, land > 50 km, four-mask pass, and catalog gap > 25 km.

| Rank | Feature | Lat | Lon | Depth | VGG peak | EMAG ptp | Sediment | Plate | Gap |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `sm-ee3e14bf3344` | 40.02 | 133.86 | -961 m | 74.5 E | 132.1 nT | 199 m | 448 km | 48 km |
| 2 | `sm-693399e0e660` | 64.67 | -59.06 | -479 m | 20.8 E | 117.8 nT | 331 m | 2,843 km | 250 km |
| 3 | `sm-c1af38bc0417` | 36.27 | -172.01 | -5,405 m | 20.9 E | 94.0 nT | 96 m | 1,637 km | 75 km |
| 4 | `sm-00607ced6c5c` | -37.18 | 166.12 | -1,595 m | 23.9 E | 74.0 nT | 466 m | 812 km | 43 km |
| 5 | `sm-8da5cdda89ad` | -55.25 | -76.33 | -4,009 m | 21.1 E | 113.8 nT | 340 m | 158 km | 29 km |
| 6 | `sm-18bccbadcf5b` | -35.23 | 47.23 | -3,558 m | 25.5 E | 134.4 nT | 403 m | 346 km | 37 km |
| 7 | `sm-547d1f50403a` | -49.90 | 48.89 | -4,246 m | 22.2 E | 88.2 nT | 465 m | 1,068 km | 39 km |
| 8 | `sm-c7de9de4d3ac` | -34.97 | -114.64 | -3,098 m | 20.9 E | 74.4 nT | 23 m | 242 km | 34 km |
| 9 | `sm-3c4db899f598` | -33.80 | -119.53 | -3,342 m | 25.7 E | 49.9 nT | 33 m | 766 km | 53 km |
| 10 | `sm-bb3ff63fd910` | -38.22 | -78.30 | -4,019 m | 20.1 E | 48.5 nT | 99 m | 378 km | 65 km |

## Outputs

- `data/candidates/unmapped_targets_strict.csv` — **33** strict targets
- `data/candidates/unmapped_targets_broad_100.csv` — the original 100, including
  the 16 shallow/coastal cells that should not be used
- `data/candidates/global_geophysics.csv` — all 9,442 with masks, depth, land
  distance, gap flag
- `data/candidates/global_geophysics_ocean.csv` — 1,701 ocean rows
- `data/candidates/global_geophysics_summary.json`
- `server/global_geophysics.py`

## Why not 1,000

The 9,442 denominator was 82% land. After ocean masking, strict masks, depth,
land distance and the >25 km catalog gap, **33** targets remain.

A 1,000-item list would require relaxing the very filters that make the list
credible. The defensible outputs are:

- **33 strict multi-physics targets**
- **35 sonar-backed review candidates**
- **15 strict finalists**
- **0 expert-confirmed discoveries**
