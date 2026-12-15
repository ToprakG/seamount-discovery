# Per-File Navigation and Swath Archives — 2026-12-16

## R2R navigation

R2R publishes a processed `r2rnav_geocsv` product (time, latitude, longitude)
per cruise. The manifest builder queried all 125 cruises behind the 173
targeted rows:

| Metric | Count |
|---|---:|
| Targeted rows | 173 |
| Unique cruises | 125 |
| Cruises with a navigation product | 58 |
| Rows with navigation | 74 |
| Rows without navigation | 99 |

Files:

- `data/candidates/targeted_nav_manifest.csv` — one row per targeted candidate
  with cruise, fileset, size, R2R URL, and NCEI archive URL.
- `server/r2r_nav_manifest.py` — rebuilds the manifest.
- `server/r2r_nav.py` — downloads a product, parses the GeoCSV, maps every raw
  file timestamp to a position, and ranks files by distance to the candidate.

Blocker: the R2R download redirects to
`https://www.ncei.noaa.gov/archive/accession/0181416/...`, which returned HTTP
503 on 2026-12-16. The manifest and parser are ready; rerun when the archive is
back:

```bash
PYTHONPATH=src .venv/bin/python -m server.r2r_nav --cruise FK140307 \
  --fileset 603191 --candidate-lat 18.0 --candidate-lng -160.0
```

The 99 rows without R2R navigation are older non-US cruises (JAMSTEC, Scripps
legacy). They need per-file navigation from the raw files or a direct request.

## Swath archives checked

| Archive | Status | Actual swath? | Fit for this pool |
|---|---|---|---|
| NCEI multibeam mosaic | Already used | Yes (gridded) | 17.6% of the ocean pool |
| EMODnet | Already used | Yes (gridded) | 4 candidates |
| R2R raw multibeam | Same files as NCEI raw | Yes | 58 cruises have nav |
| NOAA BlueTopo (S3) | Accessible | Yes (tiles) | US waters only; no candidates |
| NOAA DCDB CSB (S3) | Accessible | Soundings, not swaths | Global but point tracks |
| MGDS | Adapter built | Processed swath files, per-file nav | **25/29 candidates have files**; download endpoint 404 |
| JAMSTEC J-DOSS | 404 at tested URL | Unknown | Needs the correct portal path |

No public global swath-footprint archive covers these remote candidates. The
realistic new-swath sources remain the raw surveys already in the queue and
MGDS, which is reachable and should be the next adapter.

## MGDS adapter (2026-12-16)

MGDS exposes a FileServer with **per-file** MBSystem records (start/stop
coordinates, timestamps, data UID). Unlike a cruise trackline, each record is
an actual multibeam file.

`server/mgds_adapter.py` queries a ±0.35° box around each passing candidate and
filters `file_format=MBSystem`.

| Metric | Count |
|---|---:|
| Candidates tested | 29 |
| With MGDS MBSystem files | **25** |
| Nearest file within 20 km | **22** |
| Nearest file within 50 km | 25 |

Top hits:

| Feature | MGDS files | Nearest | Entry | File |
|---|---:|---:|---|---|
| `sm-4f96f9803749` | 61 | 0.3 km | MV1105 | `.mb59` |
| `sm-70ecc35d9d68` | 49 | 0.6 km | GENE03RR | `.mb41` |
| `sm-2de073b73e80` | 53 | 1.1 km | AT37-05 | `.mb59` |
| `sm-672e6f6de179` | 31 | 2.8 km | — | `.mb*` |
| `sm-16c692cc9006` | 12 | 2.3 km | — | `.mb*` |

Files: `mgds_coverage.csv`, `mgds_files.csv`, `mgds_coverage.json`.

Blocker: the FileDownloadServer redirects to
`api.marine-geo.org/tools/search/download_file_service.php?...`, which returned
HTTP 404 for the tested UID (736540). The coverage manifest is usable now; the
measurement step waits on a working download path.

## Ship / USV ask

`docs/TRANSIT_PROPOSAL.md` turns the 30 passing candidates into a transit ask:
opportunistic 12–24 h detours are recommended over a dedicated 28–32 day leg.
The top 12 targets and example cruise corridors are listed there.
