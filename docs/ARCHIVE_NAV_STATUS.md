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

Resolved: the R2R download redirects through the NCEI archive and needs a
cookie jar. With cookies it resolves to an NCEI directory containing GeoCSV
files (`*_1min.geoCSV`, `*_bestres.geoCSV`). `server/r2r_nav.py` now follows
the listing, downloads the GeoCSV, and maps raw-file timestamps to positions.

Live test, `KN204-02` (fileset 603627):

- 16,564 nav points over 11.5 days
- 376 raw files ranked by distance to `sm-cc12406e878c`
- nearest file `sb20111218212720.xse.mb94.gz` at **7.1 km**
- the file was downloaded, format 94 detected, and gridded: 655 m relief,
  9.1 km offset → rejected shape (the file's edifice is not the candidate)

The 99 rows without R2R navigation are older non-US cruises (JAMSTEC, Scripps
legacy). They still need per-file navigation from the raw files or a request.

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

Resolved: the working download is a POST to
`https://api.marine-geo.org/services/download/download_accept.php` with
`client=DataLink`, `force_download=1`, `data_uids=<uid>`, `purpose=Research`.
It returns a tar with the `.mb*.gz` file. `server/mgds_measure.py` downloads,
decompresses, grids with MB-System, and measures.

Full pass over the 22 passing candidates with an MGDS file within 20 km:

| Outcome | Count |
|---|---:|
| Independently confirmed | **15** |
| Conflict (MGDS peak 12–15 km off) | 3 |
| No data | 4 |

The 15 confirmed include the hero `sm-00f7478069cd` (GLOR04MV, 1,051 m /
3.6 km vs NCEI 1,313 m / 4.3 km). All 15 show relief ≥ 436 m and offsets within
2 km of NCEI. Conflicts: `sm-d684b7f4842f`, `sm-204d91f48d23`,
`sm-0fba3de1c34f` (flagged `mgds_flag=conflict` in the packet).

The packet now carries `mgds_status`, `mgds_survey`, `mgds_relief_m`,
`mgds_offset_km`, `independent`, and `mgds_flag`. Of the 30 pass candidates:
15 replicated, 3 conflict, 4 no data, 8 untested.

Files: `data/candidates/mgds_measurements.csv/.json`.

The same adapter over the **173 targeted rows** found:

| Metric | Count |
|---|---:|
| Targeted rows | 173 |
| With MGDS MBSystem files | **154** |
| Nearest file within 20 km | **114** |
| Nearest file within 50 km | 141 |

Files: `mgds_targeted_coverage.csv`, `mgds_targeted_files.csv`,
`mgds_targeted_coverage.json`. The `.mb59` and `.mb94` formats were added to
the detector.

## Ship / USV ask

`docs/TRANSIT_PROPOSAL.md` turns the 30 passing candidates into a transit ask:
opportunistic 12–24 h detours are recommended over a dedicated 28–32 day leg.
The top 12 targets and example cruise corridors are listed there.
