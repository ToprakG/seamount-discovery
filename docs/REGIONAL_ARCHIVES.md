# Regional Archives — 2026-12-06

The regional-archive pass is now implemented and run over the 222-candidate
credible pool (207 credible + 15 verified finalists).

## Working adapters

| Archive | Service | Region | What it proves |
|---|---|---|---|
| **EMODnet Bathymetry** | WFS `emodnet:hr_bathymetry_area` | Europe / NE Atlantic / Mediterranean | high-resolution bathymetry survey area, with download URL |
| **JAMSTEC DARWIN** | ArcGIS `JAMSTEC_DARWIN_GEOJSON_Test` | NW Pacific | survey trackline near the candidate |
| **USGS CMGP** | ArcGIS `Bathymetry_Footprints` | US waters | published USGS bathymetry footprint |
| **NIWA** | ArcGIS `NIWA_multibeam_swath_coverage_2013` | New Zealand EEZ | actual multibeam swath coverage |
| **Geoscience Australia** | `Bathymetry_Topography/MapServer/identify` | Australian region | regional depth at the candidate |
| **GNS** | ArcGIS `Undersea_Features` | New Zealand / global names | named undersea feature context, not sonar |

The earlier source probe also covers NOS hydro footprints and CSB line
footprints; those are unchanged.

## Results — 222 credible candidates

| Archive | Candidates with a hit |
|---|---:|
| EMODnet high-resolution area | **4** |
| JAMSTEC survey trackline | **55** |
| USGS bathymetry footprint | **0** |
| NIWA multibeam swath | **1** |
| Geoscience Australia depth | **12** |
| GNS named feature | 140 |
| **Any sonar archive (EMODnet/JAMSTEC/USGS/NIWA/GA)** | **68** |

JAMSTEC tracklines are not the same as multibeam coverage: a cruise track can
pass near a seamount without acquiring a usable swath. It is a lead to raw
data, not a confirmation. EMODnet, USGS, and NIWA are actual survey-area or
coverage layers.

## The 15 verified finalists

Only **one** has a regional sonar-archive hit:

| Feature | Lat | Lon | Archive | Distance |
|---|---:|---:|---|---:|
| `sm-672e6f6de179` | 15.389 | -100.573 | JAMSTEC DARWIN trackline | **1.0 km** |

The other 14 finalists have no EMODnet, JAMSTEC, USGS, NIWA, or GA hit. This is
consistent with their setting: remote intraplate Pacific/Atlantic/Indian ocean,
outside the regional archives' footprints.

The `sm-672e6f6de179` hit is the highest-value new lead because a JAMSTEC cruise
track passes within 1 km. The next step is to pull that cruise's bathymetry
products and run the same relief/offset test.

## Other strong regional leads

| Feature | Archive | Nearest | Note |
|---|---|---:|---|
| `sm-7c8a465d99b7` | EMODnet | 0.9 km | Alboran high-resolution area |
| `sm-cc1e6544d5b3` | EMODnet | 0.6 km | Mediterranean high-resolution area |
| `sm-eb72ba773d39` | EMODnet | 0.0 km | inside a high-resolution area |
| `sm-6c7eafa09381` | EMODnet | 2.3 km | Mediterranean high-resolution area |
| `sm-730865e12309` | JAMSTEC + NIWA | 13.3 km | SW Pacific, two archives |
| `sm-bde10cf08d40` | JAMSTEC | 0.0 km | NW Pacific |
| `sm-92827e69dc9d` | JAMSTEC | 0.1 km | NW Pacific |
| `sm-214cb314980f` | JAMSTEC | 1.4 km | NW Pacific |
| `sm-5ef5713eb2e9` | JAMSTEC | 2.6 km | NW Pacific |
| `sm-13f810abf7f8` | JAMSTEC | 2.5 km | NW Pacific |

## First-pass measurements of the four EMODnet grids

The downloaded grids were sampled in a 15 km disc around each candidate using
`server.regional_measure.py`.

| Candidate | Grid | Relief | Peak offset | Valid | Result |
|---|---|---:|---:|---:|---|
| `sm-cc1e6544d5b3` | Tyrrhenian Sea | **1,023 m** | 2.5 km | 0.29 | **sonar edifice confirmed** |
| `sm-eb72ba773d39` | SantoriniArea | 406 m | 27.4 km | 0.80 | rejected — peak 27 km off-centre |
| `sm-7c8a465d99b7` | 181024-Alboran | — | — | 0.00 | no valid soundings within 15 km |
| `sm-6c7eafa09381` | Ischia_Procida | — | — | 0.00 | no valid negative soundings |

The Tyrrhenian candidate (`sm-cc1e6544d5b3`) is the only one with a credible
sonar edifice: 1,023 m relief, 2.5 km peak offset, 29% valid coverage. It is
**not promoted to a finalist** because GlobSed gives ~2,994 m sediment there;
the shape may be a sediment-covered basement high rather than a pristine
seamount. It belongs in the expert-review packet, not the verified set.

`sm-eb72ba773d39` has 406 m relief but its peak is 27 km from the candidate, so
the gravity pick and the sonar peak do not match.


## GA and NIWA measurements

The 12 GA and 1 NIWA matches were sampled on a 9×9 regional grid, not just a
single depth. Results:

| Outcome | Count |
|---|---:|
| Sonar-confirmed shape | **6** |
| Rejected shape | 7 |
| Context-clean survivors | **4** |

Clean GA survivors:

| Feature | Relief | Offset | Catalog gap | Sediment | Plate |
|---|---:|---:|---:|---:|---:|
| `sm-ac0f11cffc44` | 444 m | 3.3 km | 109 km | 618 m | 155 km |
| `sm-88a29cc448ae` | 401 m | 2.7 km | 71.5 km | 474 m | 1,562 km |
| `sm-d450c5742d57` | 381 m | 3.3 km | 43.1 km | 390 m | 478 km |
| `sm-ec8f5a2fa42c` | 329 m | 5.7 km | 32.2 km | 317 m | 480 km |

The NIWA candidate `sm-730865e12309` has 750 m relief but sits 44 km from a
plate boundary, so it is rejected by the strict 50 km cut. `sm-9e95bda33983`
has 320 m relief and a 49.9 km plate distance — borderline.

Files: `data/candidates/regional_measurements_ga_niwa.csv`,
`regional_measurements_ga_niwa_context.csv`.

## Downloaded artifacts

The four EMODnet areas and the JAMSTEC track are now in `data/regional/`:

- `data/regional/emodnet/280_181024-Alboran.emo.zip`
- `data/regional/emodnet/280_201201-Tyrrhenian_Sea.emo.zip`
- `data/regional/emodnet/252_CNR-02-04-Ischia_Procida_HR.emo.zip`
- `data/regional/emodnet/269_SantoriniArea.emo.zip`
- `data/regional/jamstec/yokosuka_track_1878.geojson`
- `data/regional/jamstec/YK13-05_cruise_report.pdf`

Each zip is unpacked to `.emo` + `.nc` + metadata. See
`data/regional/README.md` and `manifest.csv` (sizes + SHA-256).

The downloaded grids are **survey areas, not guaranteed edifice measurements**.
First checks: Alboran is mostly no-data/land at the candidate cell; Ischia is
shallow (2–108 m); Tyrrhenian is 18% valid and partly shelf; Santorini is the
only one with a clean deep grid (62% valid, −1,652 to −30 m). Sample the
candidate footprint before treating any cell as a seamount.

The JAMSTEC layer exposes only ship/ObjectId/geometry. The track is the
YOKOSUKA QUELLE2013 return transit (San Juan → Panama → Pacific → Yokosuka);
YK13-05 is the Caribbean leg. The Pacific transit cruise ID and raw MBES are
not exposed, and the DARWIN host timed out from this network.

**MB-System:** Docker image is **1.65 GB compressed**, roughly **4–6 GB** on
disk after extraction, plus 3–10× the raw swath size for processing scratch.
Budget ~16 GB for this pull; current free space is ~80 GB.

## Files

| File | Content |
|---|---|
| `data/candidates/regional_coverage.csv` | 222 rows, all archive fields |
| `data/candidates/regional_coverage_summary.json` | counts by archive |
| `data/candidates/regional_measurements.csv` | EMODnet grid measurement at the four candidates |
| `data/candidates/regional_measurements_summary.json` | measurement verdicts |
| `server/regional_archives.py` | adapters |
| `server/regional_probe.py` | batch runner |

Reproduce:

```bash
PYTHONPATH=src .venv/bin/python -m server.regional_probe
PYTHONPATH=src .venv/bin/python -m server.regional_measure
```

## Honest limits

- **USGS** returned 0 because the credible pool has no US candidates; the
  adapter is tested and works on US waters.
- **NIWA** is NZ-EEZ only; one candidate falls inside.
- **GNS** is names, not sonar; do not count it as coverage.
- **JAMSTEC** is tracklines, not swaths; check the cruise data before calling
  it sonar.
- **EMODnet** is the strongest new archive: four candidates sit inside or within
  2.3 km of high-resolution bathymetry areas with direct download URLs.
- The regional pass does not turn any candidate into a confirmed discovery. It
  narrows the survey queue.
