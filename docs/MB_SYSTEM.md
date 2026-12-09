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
