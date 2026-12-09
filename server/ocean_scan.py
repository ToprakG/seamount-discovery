"""Full-ocean candidate scan.

Runs the detector over the full 30 x 72 global 5-degree tile plan, extracts every
candidate that passes the balanced morphology filter, deduplicates at 5 km, and
imports new candidates into the pipeline state.

    PYTHONPATH=src .venv/bin/python -m server.ocean_scan
    PYTHONPATH=src .venv/bin/python -m server.ocean_scan --limit-tiles 20
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from seamount_pipeline.dedup import CatalogIndex, haversine_km
from seamount_pipeline.detect import DetectorConfig, find_candidates, local_noise
from seamount_pipeline.filters import FilterConfig, evaluate_candidate
from seamount_pipeline.gravity import invert_height

from .catalog_full import FullCatalog
from .confidence import RefitConfidence
from .depth import DepthGrid
from .pipeline import connect, publish, put_evidence
from .reconcile import deduplicate
from .state import DATA_DIR, ScanState

CAND = DATA_DIR / "candidates"
TILE_DEG = 5.0
N = 300


class VggGrid:
    def __init__(self, path: Path | None = None):
        import netCDF4
        self.ds = netCDF4.Dataset(path or (DATA_DIR / "curv_SWOT_06.nc"))
        self.var = self.ds.variables["z"]
        self.lat = self.ds.variables["lat"]
        self.lon = self.ds.variables["lon"]
        self.lat_first = "lat" in self.var.dimensions[0].lower() or self.var.shape[0] < self.var.shape[1]
        self.lat_min = float(self.lat[0])
        self.lat_max = float(self.lat[-1])
        self.lon_min = float(self.lon[0])
        self.lon_max = float(self.lon[-1])
        self.lat_asc = self.lat_max > self.lat_min
        self.lon_asc = self.lon_max > self.lon_min

    def read(self, lat: float, lng: float, n: int = N):
        lat_lo, lat_hi = lat - TILE_DEG / 2, lat + TILE_DEG / 2
        lon_lo, lon_hi = lng - TILE_DEG / 2, lng + TILE_DEG / 2
        h, w = self.var.shape if self.lat_first else (self.var.shape[1], self.var.shape[0])
        row = int(round((lat_lo - self.lat_min) * 60)) if self.lat_asc else int(round((self.lat_max - lat_hi) * 60))
        col = int(round((lon_lo - self.lon_min) * 60)) if self.lon_asc else int(round((self.lon_max - lon_hi) * 60))
        row = max(0, min(row, h - n))
        col = max(0, min(col, w - n))
        raw = self.var[row:row + n, col:col + n] if self.lat_first else self.var[col:col + n, row:row + n].T
        if self.lat_asc:
            raw = np.flipud(raw)
        if not self.lon_asc:
            raw = np.fliplr(raw)
        arr = np.ma.filled(np.ma.asarray(raw), np.nan).astype(np.float32)
        finite = np.isfinite(arr)
        if finite.mean() < 0.5:
            return None
        fill = float(np.nanmedian(arr[finite]))
        arr[~finite] = fill
        if not np.isfinite(arr).all() or float(np.nanstd(arr)) < 0.5:
            return None
        return arr


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-tiles", type=int, default=0)
    ap.add_argument("--max-per-tile", type=int, default=60)
    ap.add_argument("--polar", action="store_true", help="scan only the 75-80N/S bands")
    ap.add_argument("--land-mask", action="store_true", help="skip tiles whose centre is land")
    ap.add_argument("--out", default=str(CAND / "ocean_scan.jsonl"))
    args = ap.parse_args()

    grid = VggGrid()
    catalog = FullCatalog()
    depth = DepthGrid()
    refit = RefitConfidence()
    records = []
    tiles = 0
    scanned = 0
    lat_centers = [77.5, -77.5] if args.polar else [72.5 - row * TILE_DEG for row in range(30)]
    for lat in lat_centers:
        for col in range(72):
            if args.limit_tiles and tiles >= args.limit_tiles:
                break
            lng = -177.5 + col * TILE_DEG
            tiles += 1
            if args.land_mask and depth.depth_at(lat, lng) is None:
                continue
            z = grid.read(lat, lng)
            if z is None:
                continue
            scanned += 1
            pixel_km = 1.852 * math.cos(math.radians(lat))
            cfg = DetectorConfig(
                pixel_km=pixel_km, lon0=lng - 2.5 + 1 / 120,
                lat0=lat + 2.5 - 1 / 120, pixel_deg=1 / 60, min_area_km2=30.0,
            )
            fcfg = FilterConfig.balanced(
                pixel_km=pixel_km, min_area_km2=30.0,
                min_circularity=0.35, min_jaccard=0.60,
            )
            noise = max(2.5, local_noise(z))
            cands = find_candidates(z, cfg)
            kept = 0
            for c in cands:
                if kept >= args.max_per_tile:
                    break
                px = int(round((c.lon - cfg.lon0) / cfg.pixel_deg))
                py = int(round((cfg.lat0 - c.lat) / cfg.pixel_deg))
                dec = evaluate_candidate(z, c, px, py, fcfg)
                if not dec.accepted:
                    continue
                sigma_km = max(1.2, min(10.0, c.sigma_km))
                delta = max(6.0, c.vgg_peak_e - 4.0)
                base = depth.base_depth(c.lat, c.lon, half_deg=0.5) or 4000.0
                height = invert_height(delta, sigma_km * 1000.0, base)
                if not math.isfinite(height):
                    height = 1000.0
                height = max(450.0, min(3000.0, height))
                score = 0.5
                if refit.ok:
                    score = refit.score(
                        snr=c.vgg_peak_e / noise, aspect=c.aspect_ratio,
                        jaccard=c.jaccard, r2=max(0.0, dec.metrics.get("gf_r2", 0.0)),
                        center_fraction=max(0.0, dec.metrics.get("gf_center_fraction", 0.0)),
                        coherence=max(0.0, dec.metrics.get("st_coherence", 0.0)),
                        area=c.contour_area_km2, circularity=c.circularity,
                        n_peaks=c.n_peaks,
                    )
                records.append({
                    "id": len(records),
                    "feature_id": ScanState.feature_id(c.lat, c.lon),
                    "lat": round(c.lat, 5), "lng": round(c.lon, 5),
                    "height": round(height), "vgg": round(delta, 1),
                    "confidence": round(float(score or 0.5), 3),
                    "peak_e": round(c.vgg_peak_e, 1),
                    "aspect": round(c.aspect_ratio, 3),
                    "r2": round(float(dec.metrics.get("gf_r2", 0.0)), 3),
                    "center_fraction": round(float(dec.metrics.get("gf_center_fraction", 0.0)), 3),
                    "coherence": round(float(dec.metrics.get("st_coherence", 0.0)), 3),
                    "area_km2": round(c.contour_area_km2, 1),
                    "tile_lat": lat, "tile_lng": lng,
                })
                kept += 1
            if tiles % 100 == 0:
                print(f"  {tiles} tiles · {scanned} ocean · {len(records)} candidates", flush=True)
        if args.limit_tiles and tiles >= args.limit_tiles:
            break

    print(f"scan done: {tiles} tiles, {scanned} ocean, {len(records)} raw candidates", flush=True)
    uniq = deduplicate(records, radius_km=5.0)
    print(f"deduplicated to {len(uniq)} at 5 km", flush=True)

    con = connect()
    existing = []
    for r in con.execute("SELECT lat, lng FROM candidates"):
        existing.append((float(r["lat"]), float(r["lng"])))
    idx = CatalogIndex([p[1] for p in existing], [p[0] for p in existing]) if existing else None
    added = 0
    for r in uniq:
        lat, lng = float(r["lat"]), float(r["lng"])
        if idx is not None and idx.nearest(lng, lat).distance_km <= 5.0:
            continue
        km = catalog.nearest_distance_km(lng, lat)
        con.execute(
            "INSERT OR REPLACE INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["feature_id"], lat, lng, float(r["height"]), float(r["vgg"]),
             float(r["confidence"]), km, "", "new", None, 0.0, 0, None,
             __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()),
        )
        added += 1
    con.commit()
    publish(con)
    with open(args.out, "w", encoding="utf-8") as fh:
        for r in uniq:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    summary = {"tiles": tiles, "ocean_tiles": scanned, "raw_candidates": len(records),
               "unique_5km": len(uniq), "added_to_pipeline": added, "out": args.out}
    (DATA_DIR / "research" / "ocean_scan_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
