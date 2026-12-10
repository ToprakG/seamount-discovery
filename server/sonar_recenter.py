"""Recover edifices that the gravity pick missed.

The 44 mosaic-covered queue rows were rejected because the sonar peak is
10-23 km from the gravity centre. Several have >1,000 m of relief, so the
edifice may be real while the gravity pick is displaced.

This script recenters each patch on the sonar peak, then re-runs the catalog,
sediment, plate, and name checks at the peak. A peak that is catalog-clear and
context-clean becomes a new candidate, independent of the gravity position.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import netCDF4
import numpy as np
from scipy import ndimage

from seamount_pipeline.dedup import CatalogIndex
from .crossmatch import load_sdust
from .global_geophysics import _sediment
from .sonar_confirm import ncei_patch

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
INP = CAND / "mb_mosaic_results.csv"
OUT = CAND / "sonar_recentered.csv"
SUMMARY = CAND / "sonar_recentered.json"
HALF = 0.15


def hav(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, p2p = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(p2p / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def main() -> None:
    rows = [r for r in csv.DictReader(INP.open()) if r.get("status") == "rejected_shape"]
    geo = {r["feature_id"]: r for r in csv.DictReader((CAND / "global_geophysics.csv").open())}
    queue = {r["feature_id"]: r for r in csv.DictReader((CAND / "raw_queue_v2.csv").open())}
    idx, tab = load_sdust()

    pb = json.load(open(ROOT / "data" / "catalogs" / "plate_boundaries.geojson"))
    pv = []
    for f in pb["features"]:
        c = f["geometry"]["coordinates"]
        if f["geometry"]["type"] == "LineString":
            pv += c
        elif f["geometry"]["type"] == "MultiLineString":
            for line in c:
                pv += line
    g = json.load(open(ROOT / "data" / "catalogs" / "gebco_names.geojson"))
    glon, glat, gnames = [], [], []
    for f in g["features"]:
        for x, y in f["geometry"]["coordinates"]:
            glon.append(float(x)); glat.append(float(y))
            gnames.append(f["properties"].get("NAME", ""))
    gidx = CatalogIndex(glon, glat)
    ds = netCDF4.Dataset(ROOT / "data" / "globsed" / "GlobSed-v3.nc")

    out = []
    for r in rows:
        fid = r["feature_id"]
        q = queue.get(fid, {})
        lat, lng = float(q.get("lat")), float(q.get("lng"))
        try:
            arr = ncei_patch(lat, lng, half=HALF)
        except Exception:
            continue
        valid = np.isfinite(arr) & (arr < 0)
        if valid.sum() < 50:
            continue
        depth = np.where(valid, -arr, np.inf)
        iy, ix = np.unravel_index(np.argmin(depth), depth.shape)
        rows_n, cols_n = arr.shape
        dy = (iy - (rows_n - 1) / 2) / max(1, rows_n - 1) * 2 * HALF
        dx = (ix - (cols_n - 1) / 2) / max(1, cols_n - 1) * 2 * HALF
        plat, plng = lat + dy, lng + dx
        # shape at half relief
        yy, xx = np.mgrid[0:rows_n, 0:cols_n]
        rdeg = np.hypot((yy - (rows_n - 1) / 2) / max(1, rows_n - 1) * 2 * HALF,
                        (xx - (cols_n - 1) / 2) / max(1, cols_n - 1) * 2 * HALF)
        ring = valid & (rdeg >= 0.6 * HALF) & (rdeg <= 0.95 * HALF)
        base = float(np.median(depth[ring])) if ring.sum() > 20 else float(np.median(depth[valid]))
        peak_depth = float(depth[iy, ix])
        relief = base - peak_depth
        half_depth = peak_depth + relief / 2.0
        mask = valid & (depth <= half_depth)
        lab, nlab = ndimage.label(mask)
        comp = lab[iy, ix]
        aspect = fill = None
        components = 0
        touches_edge = True
        edge_km = 0.0
        local_valid = 0.0
        if comp:
            ys, xs = np.where(lab == comp)
            h = int(ys.max() - ys.min() + 1)
            w = int(xs.max() - xs.min() + 1)
            area = len(ys)
            aspect = round(max(h, w) / max(1, min(h, w)), 2)
            fill = round(area / max(1, h * w), 2)
            sizes = ndimage.sum(mask, lab, range(1, nlab + 1))
            components = int(sum(1 for s in sizes if s >= 50))
            touches_edge = bool(ys.min() <= 1 or xs.min() <= 1 or
                                ys.max() >= rows_n - 2 or xs.max() >= cols_n - 2)
        km_per_px = 2 * HALF * 111.0 / max(1, rows_n - 1)
        rkm = np.hypot((yy - iy) * km_per_px, (xx - ix) * km_per_px)
        disc = rkm <= 5.0
        local_valid = float(valid[disc].mean()) if disc.sum() else 0.0
        edge_km = float((HALF * 111.0) - max(abs(dx), abs(dy)) * 111.0)
        shape_ok = bool(aspect is not None and aspect <= 2.5 and fill and fill >= 0.4
                        and components <= 2 and not touches_edge
                        and edge_km >= 5.0 and local_valid >= 0.8)
        n = idx.nearest(plng, plat)
        gn = gidx.nearest(plng, plat)
        pd = min(hav(plat, plng, la, lo) for lo, la in pv)
        sed = _sediment(ds, plat, plng)
        gap = float(n.distance_km)
        name_km = float(gn.distance_km)
        relief = float(r["relief_m"] or 0)
        clean = (gap > 20 and pd > 50 and sed < 500 and name_km > 50
                 and relief >= 500 and shape_ok)
        out.append({
            "feature_id": fid,
            "orig_lat": round(lat, 5), "orig_lng": round(lng, 5),
            "peak_lat": round(plat, 5), "peak_lng": round(plng, 5),
            "shift_km": round(hav(lat, lng, plat, plng), 1),
            "relief_m": round(relief, 1),
            "aspect": aspect, "fill": fill, "components": components,
            "shape_ok": shape_ok, "edge_km": round(edge_km, 1),
            "local_valid": round(local_valid, 2), "touches_edge": touches_edge,
            "catalog_gap_km": round(gap, 1),
            "plate_km": round(pd, 1),
            "sediment_m": round(sed, 1),
            "gebco_name": gnames[gn.index] if name_km <= 100 else "",
            "gebco_km": round(name_km, 1),
            "clean": clean,
        })

    out.sort(key=lambda r: (not r["clean"], -r["relief_m"]))
    fields = list(out[0].keys()) if out else []
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    summary = {
        "inputs": len(rows),
        "peaks": len(out),
        "clean": [r["feature_id"] for r in out if r["clean"]],
        "clean_count": sum(1 for r in out if r["clean"]),
        "median_shift_km": round(float(np.median([r["shift_km"] for r in out])), 1) if out else None,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    for r in out[:12]:
        print(r)


if __name__ == "__main__":
    main()
