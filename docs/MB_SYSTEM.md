# MB-System Processing and JAMSTEC Status — 2026-12-07

## MB-System installation

Installed natively, no Docker:

```text
MB-System 5.8.3beta33
Homebrew tap: dwcaress/mbsystem
```

The Homebrew dependency chain is heavy (GDAL, GMT, Qt, VTK, OpenCV), but the
CLI tools installed cleanly. `mbinfo`, `mbgrid`, `mbdatalist` and the rest are
in `/opt/homebrew/bin`.

## Raw survey processed

NCEI survey **SOJN07MV** (R/V Melville, 1997, SeaBeam 2000):

- 7 raw files, 39 MB
- MB-System format **32** (`MBF_SB2000SB`)
- Candidate `sm-a00ffd8ed9dd` at -38.41991, 149.91163
- Nearest track 0.3 km
- Regional download: `data/raw_mbes/SOJN07MV/`

### Commands

```bash
# datalist: absolute path, format 32, weight 1.0
mbdatalist-style list: SBedit.97apr10 32 1.0 ...

mbinfo -I sojn.mb-1
mbgrid -I sojn.mb-1 -O mbgrid_out \
       -R 149.55/150.25/-38.85/-38.05 -E 100 -A2 -N
gmt grd2xyz mbgrid_out.grd -s > mbgrid_out.xyz
```

The full workflow is automated in `server/mb_process.py`.

## Result

| Metric | Value |
|---|---:|
| Base depth | 2,401 m |
| Summit depth | 1,592 m |
| Relief | **809 m** |
| Relief / gravity height | 1.50 |
| Peak offset | **5.1 km** |
| Valid coverage in 15 km disc | **100%** |
| Verdict | **sonar edifice confirmed** |

Peak: 149.857°E, -38.403°N.

This is a new **MB-System sonar-confirmed candidate**, not a finalist:

| Context | Value |
|---|---:|
| Tier | B |
| Height | 540 m |
| Catalog gap | 68.6 km (SDUST) |
| Nearest GEBCO name | 512 km (Woolnough) |
| GlobSed thickness | **1,512 m** |
| Nearest plate boundary | 1,531 km |

The 1,512 m sediment cover means it may be a buried basement high rather than a
pristine volcanic seamount. It belongs in expert review, not the verified set.

Outputs:

- `data/raw_mbes/SOJN07MV/mbgrid_out.grd`
- `data/raw_mbes/SOJN07MV/mbgrid_out.xyz`
- `data/raw_mbes/SOJN07MV/measurement.json`
- `data/candidates/mb_system_measurements.csv`


## Batch result

The automated batch (`server/mb_batch.py`) processed **102** high-value Tier-B
track leads (nearest track ≤25 km, score ≥0.70, catalog gap ≥20 km):

| Outcome | Count |
|---|---:|
| Sonar-confirmed edifice | **20** |
| Rejected shape | **18** |
| No data | **64** |
| Error / unavailable | **0** |

Of the 20 confirmed, **10 are catalog-clean and low-sediment**:

| Feature | Survey | Relief | Offset | SUDST gap | Sediment | Plate |
|---|---|---:|---:|---:|---:|---:|
| `sm-014cdc537457` | SOJN04MV | 1,059 m | 2.8 km | 39 km | 191 m | 1,704 km |
| `sm-7a5496c09623` | GLOR03MV | 943 m | 5.6 km | 31 km | 24 m | 409 km |
| `sm-fb599d0b07f0` | WEST14MV | 903 m | 3.1 km | 27 km | 55 m | 238 km |
| `sm-5256dedbc775` | WEST01MV | 826 m | 1.6 km | 49 km | 120 m | 2,191 km |
| `sm-10dff36a221f` | PPTU04WT | 734 m | 1.4 km | 33 km | 136 m | 97 km |
| `sm-d21bc6ecca14` | SPNT02WT | 607 m | 7.9 km | 28 km | 137 m | 387 km |
| `sm-d684b7f4842f` | WEST14MV | 606 m | 2.4 km | 37 km | 53 m | 116 km |
| `sm-520b56d12146` | MRTN04WT | 587 m | 5.5 km | 41 km | 97 m | 1,259 km |
| `sm-70ecc35d9d68` | COOK03MV | 523 m | 2.6 km | 45 km | 195 m | 68 km |
| `sm-4f96f9803749` | TUGA01WT | 403 m | 4.5 km | 39 km | 137 m | 63 km |

These are new **sonar-confirmed review candidates**, not finalists and not
expert-confirmed discoveries. The 10 other confirmed shapes were rejected by
context: GEBCO name <50 km, sediment >1,000 m, or plate boundary <50 km.

Files: `data/candidates/mb_batch_results.csv`,
`data/candidates/mb_batch_context.csv`,
`data/candidates/mb_system_survivors.csv`.

## Root cause of the `no_data` cases (2026-12-10)

Two engineering bugs, not missing data:

1. **gzip.** The downloader saved `*.gz` files and wrote those paths into the
   `mb-1` datalist. MB-System does not read gzip, so every compressed entry
   parsed as garbage. `mbinfo` on a 30-file gzip datalist reported 138,014
   records with longitude −1,839 to 2,978.
2. **Format detection.** `detect_format` accepted the first format with a
   nonzero record count. On `34n9601.m24.gz` (decompressed), format 11 reported
   61,449 records with longitude ±4.7×10¹⁵; the correct format was 24, with
   8,435 records and coordinates −39.05 to −36.24, 34.63 to 37.53.

Fix: decompress after download, validate `mbinfo` coordinates/depth/time before
accepting a format, prefer the extension hint, and log a reason for every
`no_data` case. Code: `server/mb_batch.py`.

Retry of the downloaded surveys:

| Outcome | Before | After retry | After batches |
|---|---:|---:|---:|
| Sonar-confirmed | 20 | **23** | **29** |
| Rejected shape | 18 | **20** | **24** |
| No data | 64 | **59** | **49** |

Five cases moved in the first retry: three became confirmed (`sm-39b982d4d86c`,
GENE01RR, 1,522 m relief; `sm-0cd68f3cbabc`, B00022, 566 m; `sm-055020ce7423`,
B00065, 319 m) and two became rejected shapes. Later passes added
`sm-c18c442f7ce0` (AII4L2, 867 m), `sm-a502f681a9f0` (RP15SU83, 792 m),
`sm-2502eef8bd4a` (RC2506, 1,275 m), `sm-cd769163c6d7` (B00022, 501 m),
`sm-b8c4f35a27b5` (RITS93A, 586 m), and `sm-4a389fce62cb` (KN172L17, 608 m).
The remaining 49 are mostly genuine coverage gaps: 35 empty grids and 14 with
fewer than 10 soundings within 15 km.

One new confirmation passes every criterion: `sm-4a389fce62cb` — 608 m relief,
0.3 km peak offset, 29 km catalog gap, 215 km from a plate boundary, 211 m
sediment, nearest GEBCO name 323 km. The others fail context: sediment, a named
feature, a near plate boundary, or an offset outside the detection kernel. A gap/plate/sediment/relief screen
of all 25 gives 14 that pass; 10 are already in the review set, and 4 are new
candidates pending the GEBCO name check:

| Feature | Relief | SUDST gap | Plate | Sediment |
|---|---:|---:|---:|---:|
| `sm-71c0f8791775` | 1,032 m | 38 km | 284 km | 228 m |
| `sm-c18c442f7ce0` | 867 m | 40 km | 882 km | 166 m |
| `sm-4aa6062a8e68` | 602 m | 81 km | 221 km | 249 m |
| `sm-055020ce7423` | 319 m | 30 km | 56 km | 114 m |

If all four pass the name check, the review set grows from 35 to 39, not to
45–50. The GEBCO name check removes three:

| Feature | Nearest GEBCO name | Distance | Result |
|---|---|---:|---|
| `sm-71c0f8791775` | Northeast | 1.1 km | named, reject |
| `sm-4aa6062a8e68` | Morgan | 8.5 km | named, reject |
| `sm-055020ce7423` | Astoria | 46.0 km | inside 50 km, reject |
| `sm-c18c442f7ce0` | Lynch | 441.9 km | **clear** |

The four earlier clean candidates fail the full screen: `sm-71c0f8791775` is
1.1 km from “Northeast”, `sm-4aa6062a8e68` is 8.5 km from “Morgan”,
`sm-055020ce7423` is 46 km from “Astoria”, and `sm-c18c442f7ce0` has a 6.3 km
offset against a 5.1 km limit. `sm-4a389fce62cb` passes, so the review set grows
from 35 to **36** (30 valid under the radius rule, 6 reject). The earlier +13
projection was too optimistic: most new confirmations are named, near a plate
boundary, or outside the detection kernel.

A broader pass over 122 candidates in 96 surveys is running with a 60-file and
700 MB cap per survey. Large surveys above that cap still need a targeted
per-file pull.

### Queue dedup and the mosaic shortcut

The raw queue is not deduplicated against sonar-confirmed candidates. Of the
398 unprocessed rows:

| Group | Count |
|---|---:|
| Already sonar-confirmed elsewhere | 29 |
| Inside the NCEI mosaic (coverage ≥5%) | 61 |
| Truly new, no mosaic coverage | 337 |

A patch-only pass measured the 61 mosaic-covered rows in minutes: 16 confirmed,
44 rejected, 1 no data. All 16 were already in `sonar_confirmed.jsonl`, so the
pass added no new discovery but removed 44 dead leads without a download.

The rebuilt queue (`raw_queue_v2.csv`) applies both filters before scheduling:

| Action | Rows |
|---|---:|
| Already sonar-confirmed | 61 |
| Already processed (non-confirmed) | 70 |
| Measure from NCEI mosaic | 44 |
| Targeted pull (>200 files) | 173 |
| Direct download (≤200 files) | 152 |

The targeted pull uses probe-then-target: sample 8 files across the survey, read
their true bounding boxes with `mbinfo`, then download the closest probe plus
two neighbours. In a 9-candidate test it produced 0 confirmations: several
surveys returned no probe bbox, and others had the candidate between swaths.
The method is bounded and honest, but the mosaic-first path is the reliable one.

## JAMSTEC raw MBES — blocked

The JAMSTEC DARWIN host is **network-unreachable from this machine**:

```text
www.godac.jamstec.go.jp -> 192.244.228.101
ports 21, 22, 80, 443: connection timed out
```

What we have:

- YOKOSUKA track ObjectId 1878 (GeoJSON), closest approach 0.96 km to
  `sm-672e6f6de179`
- YK13-05 cruise report PDF
- QUELLE2013 context: San Juan → Panama → Pacific → Yokosuka

What is missing:

- The NCEI-hosted JAMSTEC layer exposes only ship, ObjectId, and geometry.
- NCEI MBBDB has 37 JAMSTEC surveys, but no 2013 YOKOSUKA survey; its only
  YOKOSUKA entries are YK1999 and YK2002.
- The Pacific transit's raw MBES is therefore not obtainable without DARWIN
  access or a direct JAMSTEC request.

JAMSTEC status: **track and report pulled; raw MBES blocked at the network.**

## Next

1. Process additional Tier-B queue surveys with the same MB-System workflow.
2. Request YK13-05/transit MBES from DARWIN when the host is reachable.
3. Expert review: SOJN07MV candidate, the EMODnet Tyrrhenian candidate, the two
   audit survivors, and the 15 finalists.
