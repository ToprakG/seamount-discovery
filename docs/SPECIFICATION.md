# Automated Global Seamount Discovery Pipeline
## Engineering Specification — SWOT Marine Gravity + GEBCO Sonar Masks

**Version:** 1.0  
**Date:** 5 December 2026  
**Status:** Implementation-ready blueprint  
**Primary target:** uncharted seamounts 450–1,500 m tall (extendable to 3,000 m)  
**Reference architecture:** event-driven, tile-parallel, agent-orchestrated, human-in-the-loop

---

## Contents

- [0. Read this first](#0-read-this-first)
- [1. Scope, definitions and success criteria](#1-scope-definitions-and-success-criteria)
- [2. Data manifest](#2-data-manifest)
- [3. Mathematical appendix — detection and inversion](#3-mathematical-appendix--detection-and-inversion)
- [4. Novelty and sonar verification](#4-novelty-and-sonar-verification)
- [5. System architecture and compute sizing](#5-system-architecture-and-compute-sizing)
- [6. Known pitfalls and false-positive traps](#6-known-pitfalls-and-false-positive-traps)
- [7. Validation plan](#7-validation-plan)
- [8. Roadmap](#8-roadmap)
- [Appendices](#appendix-a--symbols-and-units)

---

## 0. Read this first

### 0.1 Recommended production stack

| Layer | Choice | Why |
|---|---|---|
| Gravity | **SWOT_06 VGG** (`curv_SWOT_06.nc`, 1′, 640 MB), released 15 Sep 2026 | 3 years of SWOT, time-variable ADT removal, 1.2 mGal rms vs ship gravity; best open VGG |
| Bathymetry | **GEBCO_2026** 15″ + **TID** grid | Current global terrain and direct/indirect source mask |
| Baselines | SIO 2023 (43,454) + **SDUST2026SM** (67,374) + GEBCO Gazetteer + BathyCat | Deduplication and novelty |
| Detection | Gaussian smoothing σ = 1.4′, ΔVGG ≥ 12 E, contour area ≥ 30–50 km², ellipse fit | Reproduces published methods; tunable for sub-km targets |
| Inversion | Gaussian edifice σ = 2.4H, Δρ = 1,770 kg m⁻³, forward VGG + L1 fit | Published SYNBATH/Gevorgian method; ~270 m height accuracy |
| Spatial index | PostGIS GiST + H3 res 6/7 + S2 level 12/13 | Millisecond catalog and coverage queries |
| Sonar proof | GMRT swath polygons + NOAA NCEI multibeam footprints + GEBCO TID 10–17 | Public coverage proxy; never claim “zero passes” absolutely |
| Compute | 8 vCPU, 32 GB RAM, 500 GB NVMe; no GPU | Full-globe pass in minutes once grids are staged |
| Serving | FastAPI + SSE/WebSocket + PostGIS + MapLibre/deck.gl | Live discovery feed and map |

### 0.2 The seven numbers that matter

1. **1′** — SWOT VGG grid spacing (~1.85 km at the equator), but **~8 km effective resolution**.
2. **12 E** — practical VGG detection threshold, ≈3× the 3.6–3.7 E background noise.
3. **450 m** — smallest seamount clearly identifiable in SWOT VGG at ~3.5 km depth.
4. **2.4** — characteristic σ/H ratio of small seamounts (σ = 2.4H).
5. **1,770 kg m⁻³** — basalt–seawater density contrast (2,800 − 1,030).
6. **43,454 + 67,374** — two open baseline catalogs that every candidate must be checked against.
7. **< 15 min** — estimated compute time for a full global pass on 8 vCPU after data staging.

### 0.3 Non-negotiable engineering rules

- **Do not call a candidate “discovered” until it survives catalog dedup, sonar-mask verification, and either human review or an independent gravity/bathymetry check.** Use the status taxonomy in §4.5.
- **Never treat “no public sonar coverage” as proof that no ship passed.** It means “no public track in GMRT/NCEI/IHO DCDB/TID.”
- **Never mix vertical datums.** SWOT SSH, GEBCO depth and ship soundings must be reduced to a common mean-sea-level reference before inversion.
- **Never compute radii or areas in degrees.** Use geodesic distance or an equal-area projection.
- **Version every input.** A discovery payload without a data manifest hash is not reproducible.

### 0.4 Licensing red flags

Three attractive enrichment layers are **not** commercially usable without permission:

| Layer | License | Consequence |
|---|---|---|
| TeleGeography submarine cables | CC BY-NC-SA 3.0 | Non-commercial; share-alike |
| WDPA / WDPCA marine protected areas | No commercial use | Cannot be used in a monetised dashboard without UNEP-WCMC permission |
| BathyCat global features | CC BY-NC-ND 4.0 | Non-commercial, no derivatives |

For a commercial dashboard, replace them with OSM submarine cables (ODbL), a licensed MPA source, or obtain written permission. The core SWOT/GEBCO/catalog stack is open.

---

## 1. Scope, definitions and success criteria

### 1.1 What the system does

The pipeline continuously scans the global ocean for positive vertical gravity gradient (VGG) anomalies that are:

- **isolated** (not part of a linear ridge, fracture zone, or trench outer rise),
- **roughly circular or elliptical** in plan view,
- **450–1,500 m tall** (with a configurable upper bound of 3,000 m),
- **not already present** in an open seamount catalog,
- **not covered** by public multibeam/singlebeam sonar, and
- **physically plausible** after gravity-to-height inversion and sediment correction.

It then publishes a ranked, georeferenced JSON record to a live dashboard.

### 1.2 Definitions used throughout

| Term | Definition |
|---|---|
| **Seamount** | Isolated seafloor elevation with circular/elliptical plan, comparatively steep flanks, small summit area; height ≥ 450 m |
| **Height H** | Vertical relief: H = D_base − D_summit with positive depths; with negative elevations (GEBCO/JSON) use H = D_summit − D_base |
| **Base radius R_b** | Radius at which the edifice rises ~1% of H above the surrounding seafloor; for a Gaussian, R_b = 3σ |
| **VGG** | Vertical gravity gradient, Γ_zz = ∂²Φ/∂z²; 1 Eötvös = 1 E = 10⁻⁹ s⁻² |
| **VGGA** | Vertical gradient of gravity anomaly; synonymous with VGG in the SIO/SDUST literature |
| **Direct sonar** | GEBCO TID 10–17 (singlebeam, multibeam, seismic, lidar, ENC, etc.) |
| **Indirect bathymetry** | GEBCO TID 40–44 (satellite-gravity prediction, interpolation, chart contours) |
| **Known** | Matches an existing catalog within the matching radius |
| **Novel candidate** | No catalog match, no direct TID, no public sonar coverage, confidence above threshold |
| **Verified novel** | Novel candidate plus independent confirmation (multibeam, rerun, or expert review) |

**Depth sign convention:** the equations in this document use a positive `d` for depth below sea level. GEBCO and the JSON payload use negative elevation (e.g., `base_depth_m = -3480`). Convert at the boundary. With positive depths, `H = D_base − D_summit`; with negative elevations, `H = D_summit − D_base` (equivalently `|D_base − D_summit|`).

### 1.3 Success criteria

| Metric | Target | Measurement |
|---|---|---|
| Recall, H ≥ 700 m | ≥ 80% | Against 739 well-charted seamounts and Foundation Seamounts |
| Recall, H ≥ 450 m | ≥ 55% | Against multibeam-covered test regions |
| Height MAE | ≤ 300 m | Against well-charted seamounts |
| Location error | ≤ 2 km | Distance from VGG center to surveyed summit |
| Novel-candidate precision | ≥ 70% after review | Human-labelled audit sample |
| False-novel rate | < 5% | Candidates later found in catalogs or sonar coverage |
| Global pass wall time | < 1 hour on 8 vCPU | Excluding download |
| Reproducibility | 100% | Same manifest hash → same candidate set |

### 1.4 Non-goals

- This is **not** a bathymetric survey. It produces candidates, not certified depths.
- It does **not** prove a seamount exists. It quantifies gravity evidence and novelty.
- It does **not** replace multibeam; it prioritises where multibeam should go.
- It does **not** resolve features below ~450 m or below the local VGG noise floor.

---

## 2. Data manifest

### 2.0 Master table

| Dataset | Version / year | Resolution | Size | Format | Licence | Exact URL |
|---|---|---|---|---|---|---|
| SWOT_06 VGG | 2026-09-15 | 1′ (~1.85 km) | 640 MB | NetCDF4 | Open; cite Yu 2024 + Sandwell 2021 | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/curv_SWOT_06.nc |
| SWOT_06 free-air gravity | 2026-09-15 | 1′ | 597 MB | NetCDF4 | Open; cite SIO | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/grav_SWOT_06.nc |
| GEBCO_2026 | 2026-04 | 15″ (~463 m) | 7.47 GB | NetCDF4 | Public domain | https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc |
| GEBCO_2026 TID | 2026-04 | 15″ | 3.73 GB | NetCDF4 | Public domain | https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc |
| SIO seamount catalog | 2023 | point | 4.1 MB | ZIP | CC BY 4.0 | https://zenodo.org/records/7718512 |
| SDUST2026SM | 2026-10-10 | 1′ / point | 12.7 MB | NetCDF | CC BY 4.0 | https://zenodo.org/records/23277209 |
| Yu 2024 SWOT VGG | 2024-08 | 1′ | 674 MB | GMT grid | CC BY 4.0 | https://zenodo.org/records/13315574 |
| SYNBATH | V2.0 / 2023 | 15″ | 6.2 GB | NetCDF | CC BY 4.0 | https://topex.ucsd.edu/pub/synbath/SYNBATH_V2.0.nc |
| BathyCat features | 2026 | 15″ derived | 2.7 GB + 25 MB | GeoPackage | CC BY-NC-ND 4.0 | https://doi.pangaea.de/10.1594/PANGAEA.992546 |
| GEBCO Gazetteer | current | point / line | REST | ArcGIS / WFS | GEBCO terms | https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Undersea_Features/FeatureServer/0 |
| TeleGeography cables | 2026 | line | ~754 KB | GeoJSON | CC BY-NC-SA 3.0 | https://www.submarinecablemap.com/api/v3/cable/cable-geo.json |
| GMRT swath polygons | v4.5.0 / 2026-06 | polygon (~100 m) | 60 MB | Shapefile ZIP | GMRT terms | https://gmrt.org/shapefiles/gmrt_swath_polygons.zip |
| NCEI multibeam footprints | current | polygon | REST | ArcGIS REST | US public domain | https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_footprints/MapServer/0 |
| WDPA marine | 2026-10 | polygon | REST | ArcGIS REST | No commercial use | https://data-gis.unep-wcmc.org/server/rest/services/ProtectedSites/WDPA_Marine_and_Coastal/FeatureServer/1 |
| World Bank shipping density | 2015–2021 | ~1 km | 535 MB | GeoTIFF ZIP | CC BY 4.0 | https://datacatalogfiles.worldbank.org/ddh-published/0037580/5/DR0045406/shipdensity_global.zip |
| GlobSed | 2019 | 5′ | grid | NetCDF | CC BY 4.0 (paper); verify NCEI | https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ngdc.mgg.geophysics:G01065_v3 |

Detailed notes, caveats and API examples follow.

### 2.1 Primary gravity grids — SWOT

The Scripps Institution of Oceanography (SIO) SWOT gravity release is the highest-resolution open marine gravity product available. **SWOT_06** is the current version (15 September 2026). It uses three years of SWOT 21-day-repeat data plus the 1-day-repeat phase, and removes a time-dependent Absolute Dynamic Topography (ADT), which substantially reduces Gulf Stream and diamond-gap errors.

| Product | File | Grid | Size | Units | URL |
|---|---|---|---|---|---|
| VGG / curvature | `curv_SWOT_06.nc` | 1′ global, 21,600 × 10,800 | 640 MB | Eötvös | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/curv_SWOT_06.nc |
| Free-air gravity | `grav_SWOT_06.nc` | 1′ | 597 MB | mGal | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/grav_SWOT_06.nc |
| East slope | `east_SWOT_06.nc` | 1′ | 596 MB | µrad | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/east_SWOT_06.nc |
| North slope | `north_SWOT_06.nc` | 1′ | 592 MB | µrad | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/north_SWOT_06.nc |
| Error grid | `error_SWOT06_V34.nc` | 1′ | 35 MB | mGal / E | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/error_SWOT06_V34.nc |
| Readme | `README_SWOT_06.txt` | — | 5.3 KB | — | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/README_SWOT_06.txt |
| Directory | — | — | — | — | https://topex.ucsd.edu/pub/global_grav_1min_SWOT/ |

**Independent SWOT_04 VGG release (validation):** `vgg_swot.grd` (674 MB, CC BY 4.0) from Yu et al. (2024), Zenodo record 13315574. Use it to reproduce the *Science* paper and as an independent cross-check; it is not a replacement for SWOT_06.

**Previous version for reproducibility:** `curv_SWOT_04.nc` (641 MB), used by SDUST2026SM and many 2025–2026 papers. Keep it if you need to reproduce published catalogs.

**Reference grids:** The older nadir-only V32/V33 products are at `https://topex.ucsd.edu/pub/global_grav_1min/`. They are useful as a cross-check but have ~12–16 km resolution and a 20–30 E detection floor.

**CRS and registration:** geographic longitude/latitude, WGS84 (EPSG:4326), 1 arc-minute spacing. The `.nc` files are lon–lat grids; the `.img` files are GMT grids with `*10` integer scaling and must be read with GMT `img2grd` or converted. The 1′ spacing is oversampled relative to the ~8 km effective resolution; do not treat adjacent pixels as independent.

**Citation:** Yu, Y., Sandwell, D. T., & Dibarboure, G. (2024). Abyssal marine tectonics from the SWOT mission. *Science*, 386(6727), 1251–1256. https://doi.org/10.1126/science.ads4472; and Sandwell, D. T., Harper, H., Tozer, B., & Smith, W. H. (2021). Gravity field recovery from geodetic altimeter missions. *Advances in Space Research*, 68(2), 1059–1072. https://doi.org/10.1016/j.asr.2019.09.011.

**NASA/CNES equivalents:** SWOT L2 KaRIn low-rate SSH products are distributed by PO.DAAC (https://doi.org/10.5067/SWOT-SSH-2.0). They are the raw input, not a ready-made VGG grid. The SIO product is the practical endpoint for this pipeline.

### 2.2 Bathymetry and sonar masks — GEBCO

**GEBCO_2026** is the current global 15 arc-second terrain model, released April 2026. It includes a Type Identifier (TID) grid that records the source-data type for every cell. This is the core sonar mask.

| Product | File | Grid | Size | Format | URL |
|---|---|---|---|---|---|
| GEBCO_2026 (ice surface) | `GEBCO_2026.nc` | 15″ global, 86,400 × 43,200 | 7.47 GB | NetCDF4 | https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc |
| GEBCO_2026 (sub-ice) | `GEBCO_2026_sub_ice.nc` | 15″ | 7.47 GB | NetCDF4 | https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/sub_ice_topography_bathymetry/netcdf/GEBCO_2026_sub_ice.nc |
| GEBCO_2026 TID | `gebco_2026_tid.nc` | 15″ | 3.73 GB | NetCDF4 | https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc |
| Zipped archives | `.zip` | 15″ | 4.25 GB / 4.40 GB / 99 MB | NetCDF zip | same directories |
| GeoTIFF / ASCII | 8 tiles each | 15″ | 4–18 GB | GeoTIFF / ASCII | same directories |

**CRS and datum:** EPSG:4326, 15 arc-second pixel-centre grid, elevation/depth in metres relative to mean sea level. The TID grid is co-registered cell-for-cell with the bathymetry.

**TID codes used by this pipeline:**

| Class | Codes | Meaning | Pipeline use |
|---|---|---|---|
| Direct | 10 | Singlebeam | Mapped; reject novelty |
| Direct | 11 | Multibeam | Mapped; reject novelty |
| Direct | 12 | Seismic | Mapped; reject novelty |
| Direct | 13 | Isolated sounding | Partially mapped; penalise |
| Direct | 14 | ENC sounding | Partially mapped; penalise |
| Direct | 15 | Lidar | Mapped; reject novelty |
| Direct | 16 | Optical | Mapped; reject novelty |
| Direct | 17 | Combination | Mapped; reject novelty |
| Indirect | 40 | Satellite-gravity prediction | Candidate |
| Indirect | 41 | Algorithmic interpolation | Candidate |
| Indirect | 42 | Chart contours | Lower confidence |
| Indirect | 43 | ENC contours | Lower confidence |
| Indirect | 44 | Sounding-constrained, gravity-guided | Candidate, lower novelty |
| Indirect | 45 | Helicopter gravity | Candidate |
| Indirect | 46 | Iceberg draft | Exclude |
| Unknown | 70–72 | Pre-generated / unknown / steering | Exclude or review |

**Citation:** GEBCO Bathymetric Compilation Group 2026 (2026). The GEBCO_2026 Grid — a continuous terrain model for oceans and land at 15 arc-second intervals. NERC EDS British Oceanographic Data Centre NOC. https://doi.org/10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa.

**Licence:** public domain; attribution requested.

### 2.3 Baseline seamount catalogs

| Catalog | Version | Count | Format / size | CRS | Licence | URL |
|---|---|---|---|---|---|---|
| SIO / Gevorgian–Sandwell | 2023 | **43,454** | ZIP (`.xyhrdnc`, KMZ, XLSX), 4.1 MB | EPSG:4326 | CC BY 4.0 | https://zenodo.org/records/7718512 |
| SDUST2026SM | 2026-10-10 | **67,374** high-confidence (68,934 auto) | NetCDF, 12.7 MB | EPSG:4326, 1′ | CC BY 4.0 | https://zenodo.org/records/23277209 |
| Yu et al. SWOT catalog | 2025–2026 | ~16,000 new (reported) | Not yet public as of Dec 2026 | — | — | Contact SIO; monitor https://yaoyu9404.github.io/ |
| SYNBATH seamount list | V2.0 / 2023 | 34,295 modelled; 19,732 flagged uncharted | NetCDF grid 6.2 GB; `.nxybh` lists | EPSG:4326 | CC BY 4.0 | https://topex.ucsd.edu/pub/synbath/ ; https://zenodo.org/records/5784502 |
| BathyCat global features | 2026 | 125,514 features / 143,888 peaks | GeoPackage 2.7 GB + 25 MB | EPSG:4326 | **CC BY-NC-ND 4.0** | https://doi.pangaea.de/10.1594/PANGAEA.992546 |
| GEBCO Gazetteer | current | named features | ArcGIS REST / WFS / shapefile | EPSG:4326 | GEBCO terms | https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Undersea_Features/FeatureServer/0 |

**SIO catalog details:** The ZIP contains `all.xyhrdnc` (43,969 rows), `good.xyhrdnc` (39,399), and subsets. Each row has seven columns: longitude, latitude, height (m), radius (m), base depth (m), name, and a charted/uncharted flag based on a 2 km sounding distance. The radius column is the **3σ Gaussian base radius**, with the characteristic relation `radius ≈ 7.278 × height` (so σ ≈ 2.426H). The catalogue is a compilation of Kim–Wessel 2011 plus new picks; not every row is a confirmed seamount.

**SDUST2026SM details:** A very recent automated catalog built from **SWOT_04 VGGA + GEBCO_2025** using the ISDHEB method. It is a preprint (ESSD Discussion, November 2026) but the data are open and extremely relevant. Variables: `lat`, `lon`, `seamount_id`, `seamount_height`, `base_depth`, `major_axis`, `minor_axis`, `azimuth`, `vgg_peak`, `visual_pass_flag`. Use `visual_pass_flag = 1`.

**BathyCat caveat:** Excellent for topographic isolation and named-feature checks, but its **CC BY-NC-ND** licence blocks commercial use and derivatives. Use it only as a read-only dedup layer, or replace it with a prominence analysis you run yourself on GEBCO.

**Yu et al. 2025–2026 catalog:** Conference abstracts report ~16,000 previously uncharted seamounts at ~1 km height from SWOT. As of December 2026 the machine-readable catalog has not been openly released. The 2024 *Science* paper's supplementary materials (figs. S1–S5) are available at the DOI, but they are figures, not a catalog table. Build the ingestion adapter now; treat the SIO 43,454 + SDUST 67,374 union as the operational baseline.

### 2.4 Enrichment and impact layers

| Layer | Dataset | Resolution / format | Licence | URL |
|---|---|---|---|---|
| Submarine cables | TeleGeography Submarine Cable Map | GeoJSON lines, ~754 KB | **CC BY-NC-SA 3.0** | https://www.submarinecablemap.com/api/v3/cable/cable-geo.json |
| Cable landing points | TeleGeography | GeoJSON points | **CC BY-NC-SA 3.0** | https://www.submarinecablemap.com/api/v3/landing-point/landing-point-geo.json |
| Multibeam swath coverage | GMRT v4.5.0 (June 2026) | Shapefile polygons, 60 MB; 1,644 surveys, 44.9M km², 12.41% of ocean | GMRT terms (free, cite) | https://gmrt.org/shapefiles/gmrt_swath_polygons.zip |
| GMRT cruise index | GMRT services | JSON | GMRT terms | https://gmrt.org/services/GmrtCruises.php |
| NOAA multibeam footprints | NCEI / IHO DCDB | ArcGIS REST polygons; >9M nautical miles | US public domain | https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_footprints/MapServer/0 |
| IHO DCDB industry data | NCEI | ArcGIS REST | Public / mixed | https://gis.ngdc.noaa.gov/arcgis/rest/services/IHO/IHO_DCDB_UNCLOS_industry/MapServer |
| GEBCO TID direct mask | GEBCO 2026 | 15″ grid | Public domain | §2.2 |
| Marine protected areas | WDPA / WDPCA marine | ArcGIS REST polygons, monthly | **No commercial use** | https://data-gis.unep-wcmc.org/server/rest/services/ProtectedSites/WDPA_Marine_and_Coastal/FeatureServer/1 |
| Shipping density | World Bank Global Shipping Traffic Density | 6 GeoTIFF layers, 2015–Feb 2021, 535 MB all-vessels | CC BY 4.0 | https://datacatalogfiles.worldbank.org/ddh-published/0037580/5/DR0045406/shipdensity_global.zip |
| Ports / chokepoints | IMF PortWatch | CSV / GeoJSON / API | IMF terms | https://portwatch.imf.org/ |
| Sediment thickness | GlobSed (Straume et al. 2019) | 5′ global grid | CC BY 4.0 (paper); check NCEI | https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ngdc.mgg.geophysics:G01065_v3 |
| Seafloor geomorphology | Harris et al. 2014 global features | Shapefile | Free, cite | https://bluehabitats.org/?page_id=58 |
| Named features | GEBCO Gazetteer | ArcGIS REST / WFS | GEBCO terms | https://dservices2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/services/Undersea_Features/WFSServer?request=GetCapabilities&service=WFS |

**Practical note on shipping “lanes”:** There is no authoritative, free, global vector lane dataset. The World Bank raster is the best open global density proxy; IMF PortWatch gives chokepoint/port traffic; EMODnet gives 1 km vessel density for EU waters. For lane-level geometry, use AIS-derived density contours and skeletonisation, not a hand-drawn lane file.

**Practical note on cable access:** The old `telegeography/www.submarinecablemap.com` GitHub repository has been removed/moved (it returned 404 in December 2026). The live API endpoints in the table above are the stable interface; do not hard-code a raw GitHub path. Cache the GeoJSON locally and record its retrieval date.

**Practical note on NCEI queries:** The NCEI ArcGIS REST layer caps at 2,000 features per query (`maxRecordCount: 2000`). For a global index, page with `resultOffset`/`resultRecordCount`, or use `returnIdsOnly=true` and download geometries in batches. The same applies to the WDPA marine layer.

### 2.5 Data versioning and ingestion policy

Every release gets a `manifest.json`:

```json
{
  "dataset": "swot_vgg",
  "version": "SWOT_06",
  "retrieved_at": "2026-12-05T12:00:00Z",
  "url": "https://topex.ucsd.edu/pub/global_grav_1min_SWOT/curv_SWOT_06.nc",
  "bytes": 671088640,
  "sha256": "...",
  "grid": {"nx": 21600, "ny": 10800, "dx": 0.0166667, "crs": "EPSG:4326"},
  "citation": "Yu et al. 2024; Sandwell et al. 2021"
}
```

Rules:

- **Content-addressed storage:** path includes the SHA-256 prefix.
- **Never overwrite** a previous release; keep at least two versions.
- **Validate the grid:** dimensions, longitude range, latitude order, fill values, units, and checksum.
- **Record the readme text** for each release; it often contains processing changes that affect thresholds.
- **Prefer NetCDF for archive, Zarr for compute.** Convert once, keep both.

---

## 3. Mathematical appendix — detection and inversion

### 3.1 Grid alignment and resampling

The SWOT VGG grid (1′) and GEBCO (15″) are not co-registered. The pipeline uses the 1′ VGG grid as the analysis grid and resamples GEBCO/TID onto it.

- **Bathymetry:** area-weighted block average (4×4 GEBCO cells per SWOT cell) for base-depth estimation. Do **not** use nearest-neighbour for depth.
- **TID:** conservative maximum. If any of the 4×4 cells is direct (10–17), mark the 1′ cell as direct. This prevents a single multibeam pixel from being smoothed away.
- **Registration:** verify whether each grid is pixel-centre or gridline-registered. Apply a half-cell shift if needed; otherwise a 1′ grid and a 15″ grid can be offset by ~230 m, which is small but not negligible for 450 m seamounts.
- **Antimeridian:** work in −180…180 for storage; use H3/S2 or split at ±180 for distance queries.

### 3.2 Preprocessing

1. **Mask land and shallow water.** Use GEBCO depth ≥ 0 m, plus a 5 km coastal buffer.
2. **Mask obvious direct-sonar cells** for the detection stage? No — keep them for training/validation, but flag them. Detection can run everywhere; novelty scoring uses the mask.
3. **Remove long-wavelength trend.** The VGG grid is already a derivative and is high-pass filtered, but residual deep-source gradients remain. Fit and subtract a plane or a broad Gaussian (σ ≈ 100–200 km) within each tile.
4. **Suppress pixel noise.** Gaussian filter with σ = 1.4 grid cells (1.4′ ≈ 2.6 km). This is the SDUST2026SM choice and is well matched to the ~8 km effective resolution.
5. **Optional band-pass.** For tectonic separation, a 15–160 km band-pass is useful: wavelengths < 15 km are mostly noise/abyssal hills; > 160 km is deep compensation. The SIO VGG is already filtered at 16 km, so do not double-filter aggressively.
6. **Local noise estimate.** Compute the median absolute deviation (MAD) of VGG in an annulus 5–10σ around each candidate:  
   `σ_local = 1.4826 × MAD(VGG_annulus)`.  
   Use `σ_local` rather than a global 3.7 E, because noise rises at high latitude and near track edges.

### 3.3 Candidate detection

**Step 1 — local maxima.** On the smoothed VGG, find local maxima in a 5×5 to 9×9 window. A 7×7 window (≈13 km) works well for 450–1,500 m seamounts.

**Step 2 — contours.** Generate closed contours at 1 E intervals from the local maximum down to the base. For each maximum, collect the nested closed contours.

**Step 3 — amplitude.** For each contour `m` containing peak `r`:

```
A = VGG(r) − VGG(m)
```

Require `A ≥ A_min`. Default `A_min = 12 E` (≈3σ of the 3.6–3.7 E background). For a higher-recall mode, use `A_min = max(8 E, 2.5 σ_local)` and rely on shape/confidence to reject noise.

**Depth-adaptive option (recommended for the 450 m target):** use `12 E` for base depth ≤ 3.5 km, `8 E` for 3.5–4.5 km, and `6 E` for > 4.5 km, with a confidence penalty at the lower thresholds. A 450 m edifice at 4 km depth produces only ~9 E in the thin-sheet model, so a fixed 12 E rule systematically misses it. The lower threshold costs precision; compensate with the shape, fit, and novelty terms in §3.10.

**Step 4 — area.** The contour area must be at least `A_contour`. Published work uses 50 km² (Kim & Wessel 2011; SDUST2026SM). **For 450 m targets, 50 km² is too strict**: a 450 m seamount with σ = 1.08 km has a 3σ base area of only ~33 km². Use **30 km²** for the sub-kilometre mode, and 50 km² for the standard mode. Report which mode produced the candidate.

**Step 5 — circular/elliptical fit.** Fit a circle and an ellipse to the contour. Require:

```
|S_contour − S_fit| / S_fit ≤ 0.10       (area error ≤ 10%)
J = |S_contour ∩ S_fit| / |S_contour ∪ S_fit| ≥ 0.60   (Jaccard)
```

**Step 6 — multi-peak separation.** If a contour contains 2–5 local maxima, run marker-controlled watershed on the negative VGG field (`−VGG`) and re-run steps 1–5 on each sub-region. If >5 maxima, treat as a ridge/complex and reject or split manually.

**Step 7 — depth exclusion.** Following Kim & Wessel (2011), define seamount exclusion zones (SEZs) where GEBCO depth is shallower than 2,000 m, plus a 20 km buffer. Reject candidates inside. For the 450 m target, this is conservative; a 450 m seamount on a 1,800 m ridge is still a valid target. Use a **soft** exclusion: reject <1,000 m, penalise 1,000–2,000 m, allow >2,000 m.

**Step 8 — latitude.** Accept |lat| ≤ 66° for the primary product. Allow 66–77.6° with a confidence penalty and an ice mask. SWOT does not cover >77.6°.

### 3.4 Shape model and filtering

The edifice is modelled as a 2D elliptical Gaussian:

$$
h(x,y) = H \exp\left[-\frac{1}{2}\left(\frac{x'^2}{\sigma_a^2} + \frac{y'^2}{\sigma_b^2}\right)\right]
$$

where `(x', y')` are coordinates rotated by azimuth θ, `σ_a ≥ σ_b` are the semi-axes, and `H` is the height above base.

| Parameter | Symbol | Typical range | Reject / flag |
|---|---|---|---|
| Aspect ratio | `A = σ_a / σ_b` | 1.0–1.8 | Reject if A > 2.5; flag 2.0–2.5 |
| Circularity | `4πS/P²` | 0.5–1.0 | Reject < 0.35 |
| Base radius | `R_b = 3σ` | 3–15 km | Reject < 1.5 km or > 30 km |
| Characteristic width | `σ` | 1–10 km | Reject outside 0.8–15 km |
| Flank slope | `H/(σ√e)` | 0.1–0.35 | Reject > 0.6 (wall-like) |
| Fit quality | `R²` of radial profile | > 0.7 | Reject < 0.5 |

**Separating seamounts from linear tectonics:** use the elongation and orientation, not just the aspect ratio. Compute the structure tensor of the VGG in a 30–60 km window. A seamount has similar eigenvalues; a fracture zone or ridge has one dominant eigenvalue. Require `λ_min/λ_max > 0.35` for a seamount, and reject if the candidate's major axis aligns with a nearby ridge/fracture zone within 15°.

### 3.5 Forward VGG model (exact for a Gaussian thin sheet)

For a Gaussian edifice of height `H` and width `σ`, density contrast `Δρ`, sitting on a flat seafloor at depth `d`, the vertical gravity gradient at the surface directly above the centre is:

$$
\Gamma(0) = 2\pi G\,\Delta\rho\,H\,\Phi(\sigma,d)
$$

with

$$
\Phi(\sigma,d) = I_0\left(1+\frac{d^2}{\sigma^2}\right) - \frac{d}{\sigma^2}
$$

and

$$
I_0 = \frac{1}{\sigma}\sqrt{\frac{\pi}{2}}\;\exp\!\left(\frac{d^2}{2\sigma^2}\right)\operatorname{erfc}\!\left(\frac{d}{\sqrt{2}\sigma}\right)
$$

**Variables and units:**

| Symbol | Meaning | Units |
|---|---|---|
| `G` | gravitational constant, 6.67430 × 10⁻¹¹ | m³ kg⁻¹ s⁻² |
| `Δρ` | density contrast, ρ_rock − ρ_water | kg m⁻³ |
| `H` | edifice height | m |
| `σ` | Gaussian width | m |
| `d` | base depth below sea surface | m |
| `Φ` | geometrical kernel | m⁻¹ |
| `Γ` | VGG | s⁻²; multiply by 10⁹ for E |

This is the flat-Earth, thin-sheet (constant surface density) solution. It treats the edifice as a surface mass at the base depth, so it **underestimates** the peak of a finite edifice: real mass is distributed from `d−H` to `d`, closer to the surface. For `H/d = 0.1–0.5` the underestimate is roughly **15–30%**. Use the analytic value as a fast first guess and a lower bound, not as the production forward model.

**Finite-edifice correction (constant cross-section approximation):**

$$
\Gamma_{finite}(0) \approx 2\pi G\,\Delta\rho \int_{d-H}^{d}\Phi(\sigma,z)\,dz
$$

For `H = 1,000 m`, `σ = 2,400 m`, `d = 4,000 m`, this gives **~58 E** versus 46 E for the thin sheet (+26%). A true surface Gaussian has a cross-section that shrinks with depth, so the exact value lies between the two; use a full 3D Parker/FFT model (GMT `grdseamount` + `gravfft`, or a NumPy FFT) with the same 16 km low-pass filter used to build the SIO grid.

**Calibration example:** with `H = 1,000 m`, `σ = 2,400 m`, `d = 4,000 m`, `Δρ = 1,770 kg m⁻³`, the unfiltered thin-sheet peak is **45.8 E**. A 2D FFT of the same thin-sheet model gives 45.6 E, confirming the numerical implementation. The finite-edifice stack gives ~58 E. The SIO grid's 16 km low-pass reduces the peak to roughly **22 E** in our reproduction, so the production fit must apply the filter; calibrate the exact transfer function against the SIO grid rather than relying on a nominal 16 km cutoff. Do not compare raw analytic peaks to filtered grid values.

### 3.6 Gravity-to-height inversion

The production inversion is a **profile fit**, not a single-number lookup. The peak amplitude alone is ill-conditioned at low H and cannot separate a tall, narrow edifice from a short, broad one. Fit the full radial VGG profile.

**Algorithm:**

1. Extract a 33×33 km (or 5σ × 5σ) VGG patch around the candidate.
2. Subtract the local background (median in an annulus 5–10σ).
3. Compute the observed radial profile `Γ_obs(r)` in 1 km bins.
4. For each trial `(H, σ)`:
   - build the Gaussian edifice on the GEBCO base depth,
   - compute the 3D VGG with a Parker/FFT forward model,
   - apply the 16 km low-pass filter,
   - sample the same radial bins.
5. Minimise the L1 norm (robust to outliers):
   $$
   (H^*,\sigma^*) = \arg\min_{H,\sigma}\sum_i w_i\left|\Gamma_{obs}(r_i)-\Gamma_{model}(r_i;H,\sigma,d,\Delta\rho)\right|
   $$
6. Constrain the search: `H ∈ [100, 3000] m`, `σ ∈ [0.8, 15] km`, and add a soft prior `σ ≈ 2.4H` with weight `λ = 0.1–0.3`.
7. Refine with `scipy.optimize.minimize` (Nelder–Mead or L-BFGS-B) from the best grid point.

**Fast first guess (analytic, unfiltered):**

$$
H_0 = \frac{\Gamma_{peak}}{2\pi G\,\Delta\rho\,\Phi(\sigma,d)}
$$

Use `σ` from the ellipse fit. Then refine with the full model. If `Γ_peak` is in Eötvös, multiply by `1e-9` before evaluating; the reference `invert_height()` does this conversion internally. Do **not** iterate `H ← H(σ=2.4H)` naively; the fixed-point map can overshoot at low H. Use a bounded root-find or grid search.

**Default constants:**

| Constant | Value | Source / note |
|---|---|---|
| `ρ_rock` | 2,800 kg m⁻³ | SYNBATH / Watts et al. 2006 |
| `ρ_water` | 1,030 kg m⁻³ | Standard seawater |
| `Δρ` | 1,770 kg m⁻³ | 2,800 − 1,030 |
| `σ/H` | 2.4 | Gevorgian et al. 2023; 739 seamounts |
| `R_b` | 3σ | 99% of Gaussian mass |
| Low-pass | 16 km, 0.5 gain | SIO VGG processing |
| Search step | 25 m (H), 100 m (σ) | Then continuous refine |

**Depth-dependent detection limit (thin-sheet lower bound).** The 12 E threshold corresponds to different minimum heights depending on base depth (analytic model, σ = 2.4H, Δρ = 1,770):

| Base depth d | Minimum H at 12 E |
|---|---|
| 2,000 m | ~260 m |
| 3,000 m | ~390 m |
| 3,500 m | ~450 m |
| 4,000 m | ~520 m |
| 5,000 m | ~650 m |
| 6,000 m | ~780 m |

This table is a key design tool: a 450 m target at 5 km depth is below the 12 E threshold. Use a depth-adaptive threshold (`A_min(d)`) or a lower threshold plus stronger shape/confidence filtering.

**Quick lookup — unfiltered thin-sheet peak (E), σ = 2.4H, Δρ = 1,770 (lower bound):**

| H (m) | σ (km) | d = 3.5 km | d = 4.0 km | d = 5.0 km |
|---|---|---|---|---|
| 450 | 1.08 | 11.9 | 8.6 | 4.9 |
| 700 | 1.68 | 30.6 | 23.4 | 14.5 |
| 1,000 | 2.40 | 57.0 | 45.8 | 30.6 |
| 1,500 | 3.60 | 99.6 | 84.3 | 61.5 |
| 2,000 | 4.80 | 135.3 | 118.4 | 91.6 |

These are **unfiltered thin-sheet** values. Subtract the local background and apply the 16 km low-pass before comparing to the SIO grid. The 450 m / 3.5 km case sits at the 12 E threshold in the thin-sheet model; the finite edifice is ~15–30% stronger, so 450 m is detectable at 3.5 km but marginal at 4–5 km. This is why the 12 E rule must be depth-adaptive.

### 3.7 Base depth, summit depth, and volume

**Base depth `D_base`:** two options, use both and compare.

- **Median method (SYNBATH):** median GEBCO depth in a 90×90 km window centred on the candidate, excluding the inner `3σ` edifice. Robust and simple.
- **Foot-of-slope method (SDUST):** extract meridional and zonal bathymetric profiles; find extrema of the second derivative; retain points with slope < 7° in the flank-to-base transition; take the median depth. More accurate in sedimented or sloping terrain.

**Summit depth:** with positive depths, `D_summit = D_base − H`; with negative elevations (GEBCO/JSON), `D_summit = D_base + H`. If the computed summit rises above −100 m (negative-elevation convention), cap the height at `H = −100 − D_base` (positive `H`) so the model does not create land. Flag the candidate as “near-surface; nonlinear gravity”.

**Volume:**

Gaussian edifice:

$$
V_G = 2\pi H \sigma^2
$$

Equivalent cone with base radius `R_b = 3σ`:

$$
V_{cone} = \frac{1}{3}\pi R_b^2 H = 3\pi \sigma^2 H
$$

The Gaussian volume is 2/3 of the cone volume with the same base radius. Report `V_G` as the physical edifice volume and `V_cone` as the “conical equivalent” for communication.

**Mass:** `M = Δρ_eff × V_G`.

**Worked example:** `H = 1,000 m`, `σ = 2,400 m`, `R_b = 7,200 m`, `Δρ = 1,770 kg m⁻³`:

- `V_G = 2π × 1000 × 2400² = 3.62 × 10¹⁰ m³ = 36.2 km³`
- `V_cone = 3π × 2400² × 1000 = 5.43 × 10¹⁰ m³ = 54.3 km³`
- `M = 1,770 × 3.62 × 10¹⁰ = 6.41 × 10¹³ kg`

### 3.8 Sediment correction

Sediment burial reduces the VGG amplitude and biases `H` low. Use GlobSed 5′ total sediment thickness `T_s`.

**First-order density correction:**

$$
\Delta\rho_{eff} = \Delta\rho_{bw} - f_s\left(\rho_{sed}-\rho_w\right),
\qquad f_s = \min\left(1,\frac{T_s}{H}\right)
$$

with `ρ_sed ≈ 1,900 kg m⁻³`, `ρ_w = 1,030 kg m⁻³`. The inverted height is then scaled:

$$
H_{corr} \approx H_{inv}\frac{\Delta\rho_{bw}}{\Delta\rho_{eff}}
$$

**Burial displacement correction:** add a fraction of the sediment thickness:

$$
H_{true} \approx H_{corr} + \alpha T_s,\qquad \alpha = 0.5 \pm 0.3
$$

Calibrate `α` against well-charted seamounts in sedimented regions (Amazon Fan, Bengal Fan, Gulf of Mexico). Do **not** apply the correction blindly: if `T_s > 2 km`, the feature is a poor gravity target and should be flagged for review, not automatically promoted.

**Uncertainty:** sediment correction adds ±30% to `H` in areas with `T_s > 1 km`. Propagate it into the confidence score.

### 3.9 Height uncertainty

First-order propagation:

$$
\left(\frac{\sigma_H}{H}\right)^2 =
\left(\frac{\sigma_\Gamma}{\Gamma}\right)^2 +
\left(\frac{\sigma_{\Delta\rho}}{\Delta\rho}\right)^2 +
\left(\frac{\sigma_\Phi}{\Phi}\right)^2
$$

where `σ_Φ` comes from the fitted `σ` and `d` uncertainties (compute numerically). Practical reporting rule:

$$
\sigma_H = \max\left(270\ \text{m},\ 0.20H\right)
$$

The 270 m floor comes from Gevorgian et al. (2023); the 20% term comes from SYNBATH’s RMS misfit scaling. Report `H ± 1.96 σ_H` (95%).

### 3.10 Confidence scoring

Use a two-stage score: an interpretable evidence vector, then a calibrated logistic model.

**Evidence features (all 0–1):**

| Feature | Definition | Notes |
|---|---|---|
| `s_snr` | `1 − exp[−0.5(ΔVGG/σ_local)²]` | 0 at 0, ~0.9 at 6σ |
| `s_shape` | `exp[−0.5((A−1)/0.6)²] × clip((J−0.5)/0.5,0,1)` | Penalises elongated or poorly fitted contours |
| `s_fit` | `clip(R²,0,1)` | Radial profile fit |
| `s_depth` | Logistic window favouring 1,500–5,500 m | Deeper = harder |
| `s_lat` | `1/(1+exp((abs(lat)−62)/4))` | Polar noise penalty |
| `s_sonar` | `clip(d_track/25 km,0,1)` | 0 on a track, 1 if >25 km away |
| `s_novel` | `1 − exp(−d_known²/(2×8²))` | 0 at a catalog match, 1 if >20 km |
| `s_sed` | `1/(1+exp((T_s−1000)/500))` | Penalises thick sediment |

**Logistic score:**

$$
C = \frac{1}{1+\exp\left[-\left(\beta_0+\sum_i \beta_i x_i\right)\right]}
$$

Suggested **initial** weights (fit on labelled data before production):

| Coefficient | Value | Feature |
|---|---|---|
| β₀ | −4.0 | bias |
| β₁ | +1.2 | `s_snr` |
| β₂ | +1.5 | `s_shape` |
| β₃ | +1.0 | `s_fit` |
| β₄ | +0.8 | `s_depth` |
| β₅ | +1.5 | `s_lat` (high at low latitude) |
| β₆ | +0.6 | `s_sonar` (high when far from a track) |
| β₇ | +1.8 | `s_novel` |
| β₈ | +0.7 | `s_sed` (high when sediment is thin) |

**Calibration:** Platt scaling on:
- positives: 739 well-charted seamounts (`well_charted.nxybh`) and SIO catalog entries with sonar confirmation;
- negatives: random VGG peaks that fail shape/fit checks, plus known ridge/fracture-zone picks.

**Decision thresholds:**

| Score | Action |
|---|---|
| C ≥ 0.90 | Auto-publish as **novel candidate** (not “confirmed”) |
| 0.70 ≤ C < 0.90 | Human review queue |
| 0.50 ≤ C < 0.70 | Low-priority archive; batch review |
| C < 0.50 | Reject |

Map `C` to a 0–100 “Discovery Score” for the dashboard. Always show the evidence breakdown.

### 3.11 Threshold constants (single source of truth)

| Constant | Standard mode | Sub-km mode | Rationale |
|---|---|---|---|
| Smoothing σ | 1.4′ | 1.4′ | SDUST2026SM; matches 8 km resolution |
| Local-max window | 7×7 | 7×7 | ~13 km |
| ΔVGG minimum | 12 E | 8 E or 2.5σ_local | 3σ background vs higher recall |
| Contour area minimum | 50 km² | 30 km² | 50 km² excludes 450 m targets |
| Area fit error | ≤10% | ≤10% | SDUST2026SM |
| Jaccard | ≥0.6 | ≥0.6 | SDUST2026SM |
| Aspect ratio | ≤2.0 (reject >2.5) | ≤2.0 | Separates ridges |
| Circularity | ≥0.35 | ≥0.35 | Ellipse fit quality |
| Base depth | >2,000 m | >1,000 m soft | Kim & Wessel SEZ |
| Latitude | ≤66° | ≤66° | Sea ice / SWOT coverage |
| Height range | 450–3,000 m | 300–1,500 m | Target definition |
| σ range | 0.8–15 km | 0.8–8 km | Edifice scale |
| Density contrast | 1,770 kg m⁻³ | 1,770 kg m⁻³ | Basalt–seawater |
| σ/H prior | 2.4 | 2.4 | Gevorgian et al. 2023 |
| Low-pass | 16 km | 16 km | SIO VGG processing |
| Minimum confidence | 0.70 | 0.65 | Review threshold |

---

## 4. Novelty and sonar verification

### 4.1 Spatial indexing strategy

Use a **hybrid** index; no single index is best for every query.

| Index | Resolution / cell | Use |
|---|---|---|
| **PostGIS GiST (R-tree)** | exact geometry | Authoritative joins: catalogs, MPAs, cables, swath polygons |
| **H3** | res 6 (~36 km²), res 7 (~5 km²) | Candidate tiling, dashboard aggregation, k-ring prefilter |
| **S2** | level 12 (~5 km²), level 13 (~1.3 km²) | Exact spherical cell coverage, antimeridian-safe |
| **Shapely STRtree** | in-memory | Batch offline joins in Python |
| **DuckDB spatial** | GeoParquet | Large scans without a database |

**Candidate query:** build a geodesic circle of radius `R_b + 2 km` around the candidate. Convert to H3 cells (`h3.polyfill`) and S2 cells (`RegionCoverer`), then query PostGIS with `ST_DWithin(geog, geog, radius)`. The H3/S2 cells are a prefilter; the exact distance is always computed geodesically.

**Performance (measured, single core):**

| Operation | Data | Time |
|---|---|---|
| cKDTree build | 130,000 catalog points | 83 ms |
| 10,000 radius queries | 130,000 points | 33 ms |
| H3 res-6 lookup | 1 candidate | < 0.1 ms |
| PostGIS `ST_DWithin` | 1,000 candidates vs 130k points | 5–20 ms |

For 50,000 candidates per global pass, dedup is a few seconds, not minutes.

### 4.2 Catalog deduplication

**Match radius:** `d_match = max(5 km, 0.5 R_b + 2 km)`. A 450 m seamount with `R_b ≈ 3.3 km` gets ~5 km; a 1,500 m seamount with `R_b ≈ 10.8 km` gets ~7.4 km.

**Match conditions (all must hold):**

1. Geodesic distance ≤ `d_match`.
2. Height ratio between candidate and catalog entry ∈ [0.5, 2.0].
3. Base-depth difference ≤ 1,000 m.
4. If both have azimuth, orientation difference ≤ 45° (optional; skip for circular features).

**Algorithm:**

1. Query all catalogs (SIO, SDUST, BathyCat, Gazetteer, Yu when available).
2. Compute matches; sort by distance.
3. Greedy one-to-one assignment, but allow a candidate to match multiple catalogs (they may duplicate each other).
4. If matched → `status = known`; record the nearest catalog and distance. Keep the candidate for catalog refinement (new height/width estimate).
5. If no match but distance to nearest catalog < 10 km → `status = possible_duplicate`; send to review.
6. If no match and distance > 10 km → `status = unmatched`; proceed to sonar verification.

**Catalog-specific notes:**

- **SIO:** coordinates are VGG maxima, not necessarily summits. A 2–5 km offset is normal. Use a 5 km floor.
- **SDUST:** 1′ grid cells; coordinates are cell centres. Same offset issue.
- **BathyCat:** peaks are topographic, not gravity; offsets can be larger. Use a 10 km match radius for BathyCat only.
- **Gazetteer:** named features can be large (ridges, rises); match to the polygon/point with a 10 km buffer, and do not treat a name match as a geometric seamount match without checking the feature type.

### 4.3 Sonar coverage verification

**Sources, in order of authority:**

1. **GEBCO TID 10–17** — global, co-registered, but derived from the GEBCO compilation and may lag new surveys.
2. **NOAA NCEI multibeam footprints** — US archive, polygons with survey IDs and download URLs; >9M nautical miles.
3. **GMRT swath polygons** — global academic multibeam, v4.5.0, 1,644 surveys, 44.9M km², 12.41% of ocean.
4. **IHO DCDB industry data** — where public.
5. **Regional atlases** (EMODnet, IBCAO, IBCSO) — optional.

**Coverage fraction:**

For a candidate circle `C` (radius `R_b + 2 km`), compute:

```
f_cov = area(C ∩ union(swath polygons)) / area(C)
f_direct = area(C ∩ TID 10–17) / area(C)
```

Use an equal-area projection (EPSG:6933) or geodesic area.

**Concrete query examples:**

```bash
# Load GMRT swath polygons into PostGIS (once per GMRT release)
unzip gmrt_swath_polygons.zip
ogr2ogr -f PostgreSQL PG:"dbname=seamount" gmrt_swath_polygons.shp \
  -nln gmrt_swaths -t_srs EPSG:4326 -lco GEOMETRY_NAME=geom

# NCEI multibeam footprints for a candidate bbox (page with resultOffset)
curl -G "https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_footprints/MapServer/0/query" \
  --data-urlencode "where=1=1" \
  --data-urlencode "geometry=-111.2,-18.5,-110.6,-17.9" \
  --data-urlencode "geometryType=esriGeometryEnvelope" \
  --data-urlencode "inSR=4326" \
  --data-urlencode "spatialRel=esriSpatialRelIntersects" \
  --data-urlencode "outFields=NCEI_ID,SURVEY_ID,PLATFORM,DOWNLOAD_URL" \
  --data-urlencode "returnGeometry=true" \
  --data-urlencode "f=geojson"
```

```sql
-- Coverage fraction for one candidate (simplified; use equal-area geometry)
SELECT ST_Area(ST_Intersection(c.geom, ST_Union(g.geom))) / ST_Area(c.geom) AS f_cov
FROM candidate_circle c, gmrt_swaths g
WHERE ST_Intersects(c.geom, g.geom)
GROUP BY c.id;
```

The same pattern works for the NCEI footprints and the WDPA marine layer. Always page ArcGIS REST results (`resultOffset`, `resultRecordCount`) because the default cap is 2,000 features.

**Decision logic:**

| Condition | Status | Interpretation |
|---|---|---|
| `f_direct ≥ 0.05` | `direct_grid` | Already mapped by direct sonar; not novel |
| `f_cov ≥ 0.05` | `sonar_covered` | Public multibeam covers it; not novel |
| `f_direct < 0.05` and `f_cov < 0.05` and `d_known > 10 km` | `novel_candidate` | Best case |
| `f_direct < 0.05` and `f_cov < 0.05` and `d_known ≤ 10 km` | `possible_duplicate` | Catalog offset or new feature near known |
| No coverage but TID 42/43 | `low_confidence` | Chart contours; poor bathymetric control |
| TID 70–72 | `excluded` | Unknown/pre-generated; cannot verify |

**Important:** `f_cov = 0` means “no public polygon intersects,” not “no ship passed.” Industry, naval, and proprietary surveys are not fully represented. Phrase the dashboard as “no public sonar coverage.”

### 4.4 Proximity to sonar tracks

Distance to the nearest swath polygon edge is a confidence feature, not a binary:

- `0–5 km`: likely mapped; novelty low.
- `5–25 km`: partial/adjacent; review.
- `>25 km`: unmapped; novelty high.

For singlebeam, the TID mask is the only global proxy. A singlebeam line does not resolve a 450 m seamount’s shape, but it may have detected the summit. Treat TID 10 as “depth known, shape unknown” and reduce novelty but do not automatically reject.

### 4.5 Status taxonomy

Use these labels consistently in the API and UI:

| Status | Meaning | Public label |
|---|---|---|
| `detected` | Passed detection and shape filters; not yet deduped | “Gravity anomaly” |
| `direct_grid` | Direct sonar/TID cell intersects the candidate footprint | “Directly mapped” |
| `known` | Matches an existing catalog | “Known seamount” |
| `possible_duplicate` | Near a catalog entry but not a confident match | “Possible duplicate” |
| `sonar_covered` | Public multibeam coverage intersects | “Previously surveyed” |
| `low_confidence` | Chart contours / poor bathymetric control | “Low confidence” |
| `novel_candidate` | No catalog match, no public sonar, confidence ≥ threshold | “Candidate seamount” |
| `verified_novel` | Independent confirmation (multibeam, expert, or repeat gravity) | “Verified discovery” |
| `rejected` | Failed shape, depth, or review | Not shown |

**Never** label `novel_candidate` as “discovered” in the UI. Use “candidate” until `verified_novel`.

---

## 5. System architecture and compute sizing

### 5.1 Agent roster

The pipeline is deliberately decomposed into narrow agents so each can be retried, versioned, and scaled independently.

| Agent | Responsibility | Inputs | Outputs | Failure mode |
|---|---|---|---|---|
| `source-watcher` | Detect new releases, fetch readmes, checksum, manifest | SIO/GEBCO/Zenodo/GMRT | `manifest.json` | Retry with backoff; alert |
| `ingest` | Download, validate, convert to Zarr/COG | manifest | Zarr/COG store | Quarantine bad files |
| `tiler` | Build 10°×10° tiles with 1° halo; queue tasks | Zarr store | Tile tasks | Idempotent retries |
| `detector` | Smooth, find peaks, contour, watershed, ellipse fit | Tile VGG | Candidate Parquet | Skip tile; log |
| `inverter` | Forward model, H/σ/d/V, uncertainty | Candidate + GEBCO | Inverted Parquet | Fallback analytic |
| `deduper` | Match catalogs/gazetteer/BathyCat | Inverted + indexes | Match labels | Use cached index |
| `sonar-verifier` | Query GMRT/NCEI/TID; compute coverage | Candidate + polygons | Coverage labels | Conservative “unknown” |
| `scorer` | Confidence model, calibration | Features | Score + explanation | Use prior weights |
| `curator` | Human review UI, labels, active learning | Candidates | Labels | Queue growth alert |
| `publisher` | JSON schema, SSE, API, dashboard | Scored candidates | Public payload | Serve last good |
| `auditor` | Reproducibility, drift, data lineage | Manifests + outputs | Audit report | Block release |

**Orchestration:** Dagster (asset-centric, good lineage) or Prefect (simpler Python). Use Redis/RabbitMQ for the tile queue, Postgres/PostGIS for state, S3/MinIO for objects.

### 5.2 Data flow

```mermaid
flowchart LR
  A[SIO SWOT_06 VGG] --> W[source-watcher]
  B[GEBCO_2026 + TID] --> W
  C[SIO/SDUST/Gazetteer] --> W
  D[GMRT/NCEI/WDPA/Cables] --> W
  W --> E[(Raw object store)]
  E --> F[ingest: Zarr/COG]
  F --> G[tiler: 10° tiles + 1° halo]
  G --> H[detector]
  H --> I[inverter]
  I --> J[deduper]
  J --> K[sonar-verifier]
  K --> L[scorer]
  L --> M[(PostGIS)]
  M --> N[FastAPI + SSE]
  N --> O[Dashboard]
  L --> P[Curator UI]
  P --> Q[Labels]
  Q --> L
  M --> R[Auditor]
```

**Tile contract:** each task receives a tile ID, bounding box, halo, and manifest hash. It writes a Parquet partition keyed by `run_id/tile_id`. No task writes to a global table directly; the publisher merges idempotently.

### 5.3 Storage footprint and chunking

| Data | Raw size | Recommended compute format | Compressed estimate |
|---|---|---|---|
| SWOT VGG (1′) | 640 MB NetCDF | Zarr float32, 640×640 chunks, zstd-3 | 500–650 MB |
| SWOT gravity/slopes | 1.8 GB | Zarr (optional) | 1.5 GB |
| GEBCO_2026 | 7.47 GB NetCDF | Zarr int16 (metres), 640×640 | 1.8–2.2 GB |
| GEBCO TID | 3.73 GB NetCDF | Zarr uint8, 640×640 | 0.9–1.0 GB |
| Catalogs | < 100 MB | PostGIS / GeoParquet | < 100 MB |
| GMRT polygons | 60 MB zip | PostGIS geometry | ~200 MB |
| NCEI footprints | REST | PostGIS geometry | ~300 MB |
| **Total** | **~14 GB** | — | **~6–8 GB** |

**Why Zarr:** chunk-aligned reads, parallel workers, cloud object storage, no whole-file locks. Keep the original NetCDF as the archival copy. Use `xarray.open_zarr(..., chunks={})` and `dask` for lazy tile reads.

**Chunking rules:**

- Chunk size 640×640 at 1′ ≈ 10.7°×10.7°, which covers a 10° tile plus a 1° halo. This is the recommended alignment.
- Add a 64-pixel halo to each chunk or read the neighbouring chunks explicitly.
- Store `_FillValue`, `scale_factor`, `add_offset`, `units`, `long_name`, and `history` attributes.
- Consolidate metadata (`zarr.consolidate_metadata`).
- For GEBCO, store depth as **int16 metres** (range −11,000 to 9,000 fits; precision 1 m). For TID, **uint8**.

**Memory-mapped NetCDF alternative:** if you want a single-node MVP, `netCDF4.Dataset` with slicing works and avoids a conversion step. It is simpler but does not scale to multiple workers as cleanly. Use it for the first prototype, Zarr for production.

### 5.4 Compute sizing and measured benchmarks

**Recommended server:** 8 vCPU, 32 GB RAM, 500 GB NVMe, 1 Gbps network. No GPU.

**Measured single-core benchmarks** (Python 3.14, NumPy 2.5.5, SciPy 1.18.1; 720×720 float32 tile; Apple silicon laptop):

| Operation | Time |
|---|---|
| Gaussian filter, σ = 1.4 cells, 720² | 13.5 ms |
| Local maxima, 7×7 window, 720² | 17.1 ms |
| Threshold + connected-component label, 720² | 4.1 ms |
| 128×128 FFT forward VGG model | 1.3 ms |
| cKDTree build, 130k points | 83 ms |
| 10k radius queries, 130k points | 33 ms |

**Full-globe estimate:**

- 576 tiles (10°×10°): 576 × ~50 ms ≈ **30 s** for detection, single core.
- 50,000 candidates × 20 forward models × 1.3 ms ≈ **1,300 s** single core; **~3 min** on 8 workers.
- Dedup + sonar: **< 1 min**.
- Total compute: **< 10 min** per global pass after staging; allow **< 1 hour** end-to-end with I/O and retries.

**Memory:** each 720×720 float32 tile is ~2 MB; with 8 workers and intermediate arrays, < 2 GB. A 16 GB machine is comfortable; 32 GB gives headroom for full-resolution GEBCO reads.

**Throughput:** detection alone is tile-limited at roughly **10–20 million km²/s** on one core in this synthetic benchmark; end-to-end (detection + inversion + dedup + verification) is about **0.5–0.7 million km²/s** on 8 vCPU for the ~361 million km² ocean. The inversion, not the FFT or the filter, is the bottleneck.

**I/O:** the full GEBCO grid is 7.5 GB; do not load it globally. Read only the tile + halo. With Zarr chunks aligned to tiles, a global pass reads ~1–2 GB of compressed data.

**Scaling:** the detector and inverter scale linearly with tiles and candidates. Add workers for the inverter first; it dominates. Use a process pool, not threads, for NumPy/SciPy CPU work.

### 5.5 Scheduling and incremental updates

| Cadence | Job |
|---|---|
| On new SWOT release (≈ quarterly) | Full global re-scan; new manifest; diff against previous |
| Monthly | Refresh GEBCO/TID, catalogs, WDPA, cables, shipping |
| Weekly | Re-scan high-priority tiles (new sonar, new catalog releases, review queue) |
| Daily | Dashboard heartbeat; no new gravity data |
| On demand | Region re-scan (user click, news event, expedition) |

**Continuous does not mean hourly.** Gravity only changes when a new SWOT release lands; sonar and catalog layers change monthly. Use event-driven re-scans plus a daily dashboard heartbeat. Re-running the globe every hour wastes compute and creates false “new” churn.

**Diffing:** compare candidate sets by H3 cell + catalog match. A candidate that was `novel_candidate` and becomes `known` after a catalog update is a **catalog update**, not a retraction. Keep the history.

### 5.6 API and discovery payload

**Endpoint sketch:**

```
GET  /v1/discoveries?status=novel_candidate&min_height=450&bbox=...
GET  /v1/discoveries/{id}
GET  /v1/tiles/{z}/{x}/{y}.mvt
GET  /v1/stream            (SSE)
POST /v1/review/{id}       (curator only)
GET  /v1/manifest/{run_id}
```

**JSON schema (abridged):**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "SeamountDiscovery",
  "type": "object",
  "required": ["id", "status", "location", "morphology", "gravity", "confidence", "novelty", "provenance"],
  "properties": {
    "id": {"type": "string", "pattern": "^SMT-[0-9]{4}-[0-9]{6}$"},
    "discovered_at": {"type": "string", "format": "date-time"},
    "status": {"enum": ["detected", "direct_grid", "known", "possible_duplicate", "sonar_covered", "low_confidence", "novel_candidate", "verified_novel", "rejected"]},
    "location": {
      "type": "object",
      "required": ["lon", "lat"],
      "properties": {
        "lon": {"type": "number", "minimum": -180, "maximum": 180},
        "lat": {"type": "number", "minimum": -90, "maximum": 90},
        "h3_r6": {"type": "string"},
        "s2_l13": {"type": "string"}
      }
    },
    "morphology": {
      "type": "object",
      "properties": {
        "height_m": {"type": "number"},
        "height_sigma_m": {"type": "number"},
        "sigma_km": {"type": "number"},
        "base_radius_km": {"type": "number"},
        "base_depth_m": {"type": "number"},
        "summit_depth_m": {"type": "number"},
        "volume_km3": {"type": "number"},
        "cone_volume_km3": {"type": "number"},
        "aspect_ratio": {"type": "number"},
        "azimuth_deg": {"type": "number"},
        "sediment_thickness_m": {"type": "number"}
      }
    },
    "gravity": {
      "type": "object",
      "properties": {
        "vgg_peak_E": {"type": "number"},
        "vgg_background_E": {"type": "number"},
        "snr": {"type": "number"},
        "fit_r2": {"type": "number"},
        "model": {"type": "string", "enum": ["gaussian_thin_sheet", "gaussian_3d_fft"]}
      }
    },
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "novelty": {
      "type": "object",
      "properties": {
        "nearest_catalog": {"type": "string"},
        "catalog_distance_km": {"type": "number"},
        "tid_class": {"type": "string", "enum": ["direct", "indirect", "unknown"]},
        "direct_fraction": {"type": "number"},
        "sonar_coverage_fraction": {"type": "number"},
        "gazetteer_distance_km": {"type": "number"}
      }
    },
    "context": {
      "type": "object",
      "properties": {
        "mpa_name": {"type": ["string", "null"]},
        "cable_distance_km": {"type": ["number", "null"]},
        "shipping_density": {"type": ["string", "null"]}
      }
    },
    "evidence": {
      "type": "object",
      "properties": {
        "vgg_thumbnail_url": {"type": "string"},
        "bathymetry_profile_url": {"type": "string"},
        "review_url": {"type": "string"}
      }
    },
    "provenance": {
      "type": "object",
      "required": ["pipeline_version", "swot_version", "gebco_version", "run_id", "manifest_hash"],
      "properties": {
        "pipeline_version": {"type": "string"},
        "swot_version": {"type": "string"},
        "gebco_version": {"type": "string"},
        "run_id": {"type": "string"},
        "manifest_hash": {"type": "string"}
      }
    }
  }
}
```

**Sample payload:**

```json
{
  "id": "SMT-2026-000123",
  "discovered_at": "2026-12-05T12:34:56Z",
  "status": "novel_candidate",
  "location": {"lon": -110.93, "lat": -18.24, "h3_r6": "86b1c3d2fffffff", "s2_l13": "3e0f1a2c"},
  "morphology": {
    "height_m": 820,
    "height_sigma_m": 190,
    "sigma_km": 1.97,
    "base_radius_km": 5.9,
    "base_depth_m": -3480,
    "summit_depth_m": -2660,
    "volume_km3": 19.7,
    "cone_volume_km3": 29.6,
    "aspect_ratio": 1.2,
    "azimuth_deg": 37,
    "sediment_thickness_m": 120
  },
  "gravity": {
    "vgg_peak_E": 28.4,
    "vgg_background_E": 4.1,
    "snr": 7.7,
    "fit_r2": 0.91,
    "model": "gaussian_3d_fft"
  },
  "confidence": 0.87,
  "novelty": {
    "nearest_catalog": "SIO-2023",
    "catalog_distance_km": 18.4,
    "tid_class": "indirect",
    "direct_fraction": 0.0,
    "sonar_coverage_fraction": 0.0,
    "gazetteer_distance_km": 42.0
  },
  "context": {"mpa_name": null, "cable_distance_km": 310, "shipping_density": "low"},
  "evidence": {
    "vgg_thumbnail_url": "https://cdn.example.org/tiles/…png",
    "bathymetry_profile_url": "https://cdn.example.org/profiles/….json",
    "review_url": "https://review.example.org/SMT-2026-000123"
  },
  "provenance": {
    "pipeline_version": "0.1.0",
    "swot_version": "SWOT_06",
    "gebco_version": "GEBCO_2026",
    "run_id": "2026-12-05T02:00Z",
    "manifest_hash": "sha256:…"
  }
}
```

### 5.7 Dashboard behaviour

- **Live feed:** SSE stream of new `novel_candidate` records; each card shows location, height ± uncertainty, confidence, VGG thumbnail, and “why this is novel” evidence.
- **Map:** deck.gl H3 layer coloured by confidence; click for detail; toggle catalog, sonar coverage, TID direct mask, cables, MPAs, shipping density.
- **Detail panel:** VGG patch with contour, GEBCO bathymetry profile, forward-model fit, nearest catalog, sonar coverage fraction, review button.
- **Labels:** “Candidate” vs “Known” vs “Verified”; never “discovered” for unverified.
- **Public copy example:** “Candidate seamount · 820 m tall ± 190 m · 87% confidence · no public sonar coverage · nearest cataloged seamount 18 km away · not yet verified.” Avoid “found” or “discovered” until `verified_novel`.
- **Filters:** height, depth, confidence, region, latitude, sediment thickness, MPA/cable proximity.
- **Provenance:** every record links to the exact SWOT/GEBCO versions and run ID.

### 5.8 Observability and reproducibility

- **Structured logs** per tile: candidate counts, reject reasons, timings.
- **Metrics:** tiles processed/min, candidates/tile, pass rate by filter, confidence distribution, review queue depth.
- **Data lineage:** manifest hash → tile → candidate → payload.
- **Golden tests:** a fixed 5°×5° region (e.g., Foundation Seamounts) with known seamounts; assert candidate count and heights within tolerance.
- **Drift:** compare new SWOT release vs previous; flag tiles with >20% candidate-count change.
- **Audit:** every published payload can be regenerated from the manifest hash and pipeline version.

---

## 6. Known pitfalls and false-positive traps

**Companion document:** the literature review, false-positive taxonomy, decision
tree, threshold rationale and calibration plan are in
[`FALSE_POSITIVE_FILTERING.md`](FALSE_POSITIVE_FILTERING.md). The live scanner
implements that funnel and exposes counts at `/v1/filters`; the console shows a
cumulative filter funnel.

### 6.1 Regional traps

| Region | Why it produces false seamounts | Mitigation |
|---|---|---|
| **Bengal Fan** (5–20°N, 85–95°E) | Sediment thickness up to ~16 km; gravity reflects sediment load and basement structure, not a volcanic edifice | GlobSed > 2 km penalty; require closed bathymetric relief; review |
| **Amazon Fan** (0–5°N, 45–50°W) | 5–10 km sediment; channel/levee density contrasts | Sediment penalty; TID often direct; exclude |
| **Mississippi Fan** (25–30°N, 85–90°W) | Thick sediment, salt tectonics | Sediment penalty; salt diapir shape check |
| **Congo Fan** (5–10°S, 10–15°E) | 5–10 km sediment; turbidite lobes | Sediment penalty; review |
| **Indus Fan** (15–25°N, 60–70°E) | 5–10 km sediment; gravity highs from compaction | Sediment penalty; compare with GEBCO relief |
| **Niger Delta** (3–6°N, 5–10°E) | 5–12 km sediment; mud volcanoes | Shallow-depth exclusion; direct TID |
| **Nile Fan** (30–34°N, 25–32°E) | 5–10 km sediment; evaporites | Sediment penalty; review |
| **Trench outer rises** (Mariana, Tonga–Kermadec, Peru–Chile, Java) | Flexural bulge creates elongated VGG highs parallel to the trench | Distance-to-trench < 200 km + elongation > 2 → reject |
| **Mid-ocean ridges** (MAR, EPR, SWIR) | Ridge axis and abyssal hills are linear VGG highs | Structure tensor; aspect ratio; distance to ridge |
| **Fracture zones** (all basins) | Linear gravity ridges, often 100s of km long | Elongation; orientation; reject chains |
| **Abyssal hills** (fast-spreading EPR) | 50–100 m relief, elongated, parallel; can look like small seamounts | 450 m threshold; circularity; σ/H prior |
| **Polar seas** (Arctic >75°N, Weddell/Ross >65°S) | Sea ice, ice drafts, SWOT coverage gaps, altimetry noise | Lat >66° penalty; ice mask; exclude TID 46 |
| **Continental margins** (Argentine shelf, Norway, New Zealand, Japan) | Density contrasts, isostasy, sediment, edge effects | 50–100 km margin buffer; direct TID; review |
| **Guyots / flat-topped seamounts** (Emperor, Shatsky) | Gaussian fit overestimates height; flat summit | Flatness metric; bathymetric profile; cap height |
| **Salt diapirs / mud volcanoes** (Gulf of Mexico, Mediterranean Ridge) | Shallow, steep, high-density contrast | Depth <1,500 m; TID direct; shape; exclude |
| **Hydrothermal mounds / knolls** | Small, steep, but <450 m | Height threshold; not target |
| **Volcanic ridges / underplating** | Deep compensation; VGG high without topography | Check GEBCO relief; reject linear |

### 6.2 Algorithmic traps

| Trap | Symptom | Fix |
|---|---|---|
| **Double counting** | Two candidates on one edifice | Watershed + one-to-one dedup; min separation 0.5 R_b |
| **Chain detection** | Many aligned candidates along a ridge/FZ | Structure tensor; reject if 3+ aligned within 50 km |
| **Center offset** | VGG peak ≠ summit | Search max VGG in 5×5; use ellipse centroid; report both |
| **Height overestimate** | Shallow/narrow seamounts | Cap at D_base−100 m; nonlinear gravity correction; flag |
| **Height underestimate** | Sedimented/wide seamounts | Sediment correction; wide σ prior; review |
| **Amplitude-only inversion** | Non-unique H/σ | Fit full radial profile; use width constraint |
| **Background bias** | Regional slope inflates A | Local plane fit; annulus background |
| **Tile edge artifacts** | Duplicate/missed candidates at 10° boundaries | 1° halo; keep only central 10°; dedup by H3 |
| **Projection distortion** | Radius/area wrong at high latitude | Geodesic/equal-area (EPSG:6933) |
| **Antimeridian** | Candidate split or wrong distance | H3/S2 or split geometries |
| **Datum mismatch** | Height off by tens of metres | Common MSL datum; document |
| **TID smoothing** | Direct cell lost in 4×4 average | Conservative max (any direct → direct) |

### 6.3 Data and licensing traps

| Trap | Impact | Fix |
|---|---|---|
| **SWOT_04 vs SWOT_06** | Different noise/artifacts; published catalogs use 04 | Pin version; re-run with 06; compare |
| **1′ grid ≠ 1.85 km resolution** | Overconfidence in small features | Treat effective resolution as ~8 km |
| **GEBCO predicted depths** | TID 40–44 can smear or invent relief | Use TID mask; don't trust GEBCO shape alone |
| **Catalog duplicates** | SIO/SDUST/BathyCat overlap | Multi-catalog match; dedup before novelty |
| **Catalog coordinate offsets** | 2–5 km VGG vs summit | Distance floor; height/depth consistency |
| **TeleGeography NC-SA** | Cannot use in commercial dashboard | Replace with OSM or obtain permission |
| **WDPA no commercial use** | Cannot use in monetised product | Licensed MPA source or permission |
| **BathyCat NC-ND** | No derivatives; commercial blocked | Read-only dedup or replace with own prominence run |
| **GMRT coverage incomplete** | “No sonar” false negatives | Combine with NCEI, IHO, TID; phrase carefully |
| **NCEI footprints US-centric** | Global gaps | GMRT + TID; regional atlases |
| **Model drift** | New SWOT release changes candidate count | Golden region; diff report; recalibrate |

---

## 7. Validation plan

### 7.1 Ground truth

| Set | Use | Source |
|---|---|---|
| **739 well-charted seamounts** | Height accuracy, shape, detection | `well_charted.nxybh` in SYNBATH Zenodo |
| **Foundation Seamounts** | High-resolution VGG vs multibeam; 450 m limit | Yu et al. 2024, *Earth and Space Science* |
| **SIO 43,454** | Recall of known features; dedup | Zenodo 7718512 |
| **SDUST 67,374** | Cross-catalog agreement; recall | Zenodo 23277209 |
| **BathyCat 125k** | Topographic isolation; false positives | PANGAEA 992546 |
| **Human audit sample** | Precision of novel candidates | 200–500 random candidates per run |

### 7.2 Metrics

- **Detection recall** at H ≥ 450, 700, 1,000 m.
- **Height MAE / RMSE** and bias.
- **Location error** (km) vs surveyed summit.
- **Shape classification** AUC (seamount vs ridge/FZ/abyssal hill).
- **Novelty precision** = true novel / predicted novel, after review.
- **False-novel rate** = candidates later found in catalogs/sonar.
- **Calibration** = reliability diagram of confidence vs observed correctness.
- **Throughput** = tiles/min, candidates/min, wall time.

### 7.3 Acceptance gates

| Gate | Threshold | Action if fail |
|---|---|---|
| Recall H ≥ 700 m | ≥ 80% | Lower threshold / improve shape filter |
| Recall H ≥ 450 m | ≥ 55% | Sub-km mode; review threshold |
| Height MAE | ≤ 300 m | Recalibrate density/sediment |
| Location error | ≤ 2 km | Re-centre; check registration |
| Novel precision | ≥ 70% | Tighten confidence; improve dedup |
| False-novel | < 5% | Add catalog/sonar sources |
| Calibration | ECE < 0.10 | Refit Platt scaling |
| Reproducibility | 100% | Fix manifest/versioning |

---

## 8. Roadmap

| Phase | Duration | Deliverable |
|---|---|---|
| **0 — Reproduce** | 2 weeks | Ingest SWOT_06 + GEBCO_2026; detect on a 10° tile; compare to SDUST on the same region |
| **1 — MVP** | 4 weeks | Global detection + inversion; PostGIS dedup; static JSON feed |
| **2 — Verification** | 4 weeks | GMRT/NCEI/TID sonar masks; confidence calibration; review UI |
| **3 — Live** | 4 weeks | FastAPI + SSE + dashboard; incremental updates; audit |
| **4 — Scale** | ongoing | Active learning; Yu catalog ingestion; regional high-resolution modes; commercial licence replacements |

**First sprint recommendation:** pick the Foundation Seamounts (South Pacific) because it has both SWOT VGG and multibeam ground truth. Run the full pipeline there, compare heights to the 739-seamount set, and tune the shape/height thresholds before going global.

---

## Appendix A — Symbols and units

| Symbol | Meaning | Unit |
|---|---|---|
| `Γ` | VGG | s⁻² (1 E = 10⁻⁹ s⁻²) |
| `G` | gravitational constant | m³ kg⁻¹ s⁻² |
| `Δρ` | density contrast | kg m⁻³ |
| `H` | seamount height | m |
| `σ` | Gaussian width | m |
| `d` | base depth | m |
| `R_b` | base radius, 3σ | m |
| `V` | volume | m³ |
| `T_s` | sediment thickness | m |
| `A` | aspect ratio σ_a/σ_b | — |
| `J` | Jaccard overlap | — |
| `C` | confidence | 0–1 |
| `f_cov` | sonar coverage fraction | 0–1 |
| `f_direct` | direct TID fraction | 0–1 |

---

## Appendix B — Pipeline pseudocode

```python
# 0. Manifest and staging
manifest = source_watcher.check("swot_vgg", "SWOT_06")
store = ingest.to_zarr(manifest, chunks=(640, 640))

# 1. Tile loop
for tile in tiler.grid(step_deg=10, halo_deg=1):
    vgg = store.read("curv", tile.with_halo)
    gebco = store.read("gebco", tile.with_halo)
    tid = store.read("tid", tile.with_halo)

    # 2. Preprocess
    vgg = remove_planar_trend(vgg, sigma_km=150)
    vgg_s = gaussian_filter(vgg, sigma=1.4)  # 1.4 grid cells

    # 3. Detect
    peaks = local_maxima(vgg_s, window=7)
    contours = closed_contours(vgg_s, levels=np.arange(1, vgg_s.max(), 1.0))

    candidates = []
    for peak in peaks:
        c = outermost_valid_contour(peak, contours)
        if c is None:
            continue
        if c.amplitude < 12.0:          # E
            continue
        if c.area_km2 < 30.0:           # sub-km mode
            continue
        ell = fit_ellipse(c)
        if ell.area_error > 0.10:
            continue
        if ell.jaccard < 0.60:
            continue
        if ell.aspect_ratio > 2.5:
            continue
        if ell.circularity < 0.35:
            continue
        candidates.append(Candidate(peak, c, ell))

    # 4. Watershed multi-peak split
    candidates = watershed_split(candidates, vgg_s, max_peaks=5)

    # 5. Invert
    for cand in candidates:
        base_depth = median_depth(gebco, cand.center, window_km=90,
                                  exclude_radius_km=3*cand.sigma_km)
        inv = invert_vgg_profile(
            vgg=vgg, center=cand.center, sigma=cand.sigma_km,
            base_depth=base_depth, drho=1770,
            h_range=(100, 3000), sigma_range=(0.8, 15),
            lowpass_km=16,
        )
        if inv.height < 450:
            continue
        inv = apply_sediment_correction(inv, globsed, alpha=0.5)

        # 6. Dedup and verify
        match = deduper.match(inv, catalogs=[sio, sdust, bathycat, gazetteer])
        cov = sonar_verifier.coverage(inv, gmrt, ncei, tid)
        inv.status = decide_status(match, cov)

        # 7. Score and emit
        inv.confidence = scorer.predict(inv, match, cov)
        if inv.confidence >= 0.50:
            emit(inv, tile.id, manifest.hash)
```

---

## Appendix C — Sources and citations

**Core data**

1. Yu, Y., Sandwell, D. T., & Dibarboure, G. (2024). Abyssal marine tectonics from the SWOT mission. *Science*, 386(6727), 1251–1256. https://doi.org/10.1126/science.ads4472
2. Sandwell, D. T., Harper, H., Tozer, B., & Smith, W. H. (2021). Gravity field recovery from geodetic altimeter missions. *Advances in Space Research*, 68(2), 1059–1072. https://doi.org/10.1016/j.asr.2019.09.011
3. GEBCO Bathymetric Compilation Group 2026. The GEBCO_2026 Grid. https://doi.org/10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa
4. Gevorgian, J., Sandwell, D. T., Yu, Y., Kim, S.-S., & Wessel, P. (2023). Global distribution and morphology of small seamounts. *Earth and Space Science*, 10, e2022EA002331. https://doi.org/10.1029/2022EA002331
5. Gao, Y., Guo, J., Ya, S., Yu, D., Liu, X., & Hwang, C. (2026). SDUST2026SM: a global seamount catalog based on vertical gradient of gravity anomaly and bathymetric data. *ESSD Discussion*. https://doi.org/10.5194/essd-2026-860
6. Sandwell, D. T., Goff, J. A., Gevorgian, J., Harper, H., Kim, S., Yu, Y., et al. (2022). Improved bathymetric prediction using geological information: SYNBATH. *Earth and Space Science*, 9, e2021EA002069. https://doi.org/10.1029/2021EA002069
7. Smith, W. H. F., & Sandwell, D. T. (1997). Global sea floor topography from satellite altimetry and ship depth soundings. *Science*, 277, 1956–1962. https://doi.org/10.1126/science.277.5334.1956
8. Wessel, P. (2001). Global distribution of seamounts inferred from gridded Geosat/ERS-1 altimetry. *JGR Solid Earth*, 106(B9), 19431–19441. https://doi.org/10.1029/2000JB000083
9. Kim, S.-S., & Wessel, P. (2011). New global seamount census from altimetry-derived gravity data. *Geophysical Journal International*, 186(2), 615–631.
10. Yu, Y., Sandwell, D. T., Dibarboure, G., Chen, C., & Wang, J. (2024). Accuracy and resolution of SWOT altimetry: Foundation Seamounts. *Earth and Space Science*, 11, e2024EA003581. https://doi.org/10.1029/2024EA003581
11. Souche, A., Hartz, E. H., & Schmid, D. W. (2026). A global dataset of bathymetric features identified with prominence and isobaths analysis. *Scientific Data*, 13, 902. https://doi.org/10.1038/s41597-026-07241-z
12. Straume, E. O., et al. (2019). GlobSed: Updated total sediment thickness in the world’s oceans. *G3*, 20, 1756–1772. https://doi.org/10.1029/2018GC008115
13. Ryan, W. B. F., et al. (2009). Global Multi-Resolution Topography synthesis. *G3*, 10, Q03014. https://doi.org/10.1029/2008GC002332

**Data endpoints**

- SIO SWOT gravity: https://topex.ucsd.edu/pub/global_grav_1min_SWOT/
- SIO nadir gravity: https://topex.ucsd.edu/pub/global_grav_1min/
- GEBCO downloads: https://www.gebco.net/data_and_products/gridded_bathymetry_data/
- GEBCO TID: https://gebco.net/gebco-tid-grid
- SIO catalog: https://zenodo.org/records/7718512
- SDUST catalog: https://zenodo.org/records/23277209
- Yu 2024 VGG: https://zenodo.org/records/13315574
- SYNBATH: https://topex.ucsd.edu/pub/synbath/
- BathyCat: https://doi.pangaea.de/10.1594/PANGAEA.992546
- GEBCO Gazetteer: https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Undersea_Features/FeatureServer/0
- GMRT swaths: https://gmrt.org/shapefiles/gmrt_swath_polygons.zip
- NCEI footprints: https://gis.ngdc.noaa.gov/arcgis/rest/services/multibeam_footprints/MapServer/0
- TeleGeography cables: https://www.submarinecablemap.com/api/v3/cable/cable-geo.json
- WDPA marine: https://data-gis.unep-wcmc.org/server/rest/services/ProtectedSites/WDPA_Marine_and_Coastal/FeatureServer/1
- World Bank shipping: https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density
- IMF PortWatch: https://portwatch.imf.org/

---

## Appendix D — Benchmark details

**Environment:** Python 3.14, NumPy 2.5.5, SciPy 1.18.1, single core, macOS (Apple silicon), 720×720 float32 tiles, 128×128 FFT grids.

**Synthetic tile:** background VGG noise σ = 3.7 E plus 40 Gaussian seamounts with σ = 2–12 cells and amplitudes 15–80 E.

**Results:**

| Test | Repeats | Mean time |
|---|---|---|
| `scipy.ndimage.gaussian_filter(z, 1.4)` | 10 | 13.5 ms |
| `maximum_filter(z, 7)` + equality mask | 10 | 17.1 ms |
| `label(z > 12)` | 10 | 4.1 ms |
| 128×128 FFT forward VGG | 1,000 | 1.32 s total (1.3 ms each) |
| `cKDTree` build, 130k points | 1 | 83.1 ms |
| `query_ball_point`, 10k points | 1 | 32.7 ms |

**Interpretation:** the detector is cheap; the inverter dominates. Parallelise the inverter first. A global pass is I/O-bound, not CPU-bound, once the grids are staged.

---

*End of specification.*
