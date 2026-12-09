"""Build evidence and contact sheets for the 105-candidate label queue.

The point is to keep the label decision independent of the confidence model:
the sheet shows the VGG patch, the catalog distance and large-scale fabric, not
just the nine model features.  Fill the `label` column in the output CSV, then
run ``server.labels --score``.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, maximum_filter

from seamount_pipeline.filters import structure_tensor_metrics

from .calibrate import VggReader
from .catalog import SioCatalog
from .depth import DepthGrid
from .state import DATA_DIR

LABELS_DIR = DATA_DIR / "labels"
SHEETS_DIR = LABELS_DIR / "sheets"
SHEETS_DIR.mkdir(parents=True, exist_ok=True)


def colormap(values: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((values - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    stops = np.array([
        [0.00, 5, 10, 35],
        [0.35, 0, 120, 220],
        [0.50, 8, 8, 18],
        [0.65, 225, 80, 20],
        [1.00, 255, 255, 190],
    ])
    out = np.zeros(values.shape + (3,), dtype=np.uint8)
    for i in range(len(stops) - 1):
        a, b = stops[i], stops[i + 1]
        m = (t >= a[0]) & (t <= b[0])
        if not np.any(m):
            continue
        f = (t[m] - a[0]) / max(b[0] - a[0], 1e-6)
        for c in range(3):
            out[m, c] = (a[c + 1] + f * (b[c + 1] - a[c + 1])).astype(np.uint8)
    return out


def metrics(tile: np.ndarray, lat: float, lng: float, sigma_km: float,
            cat: SioCatalog, depth_grid: DepthGrid, f: dict) -> dict:
    n = tile.shape[0]
    px_per_deg = n / 2.0
    cx = int(round((lng - (lng - 1.0 + 1.0 / 120.0)) * px_per_deg))
    cy = int(round(((lat + 1.0 - 1.0 / 120.0) - lat) * px_per_deg))
    cx = max(5, min(n - 6, cx))
    cy = max(5, min(n - 6, cy))

    # The reader returns a north-up 2-degree tile at 1/60 degree.
    px_per_sigma = max(1.5, sigma_km / (1.852 * max(0.2, math.cos(math.radians(lat)))))

    win = int(max(3, min(30, 2.5 * px_per_sigma)))
    patch = tile[max(0, cy - win):cy + win + 1, max(0, cx - win):cx + win + 1]
    peak = float(np.max(patch))
    center = float(tile[cy, cx])
    center_ratio = center / max(peak, 1e-6)

    # Radial decay along eight rays.
    angles = np.linspace(0, 2 * math.pi, 8, endpoint=False)
    decays = 0
    for a in angles:
        vals = []
        for rr in (1.0, 2.0, 3.0):
            x = int(round(cx + rr * px_per_sigma * math.cos(a)))
            y = int(round(cy - rr * px_per_sigma * math.sin(a)))
            if 0 <= x < n and 0 <= y < n:
                vals.append(float(tile[y, x]))
        if len(vals) == 3 and vals[0] >= vals[1] >= vals[2]:
            decays += 1

    # Angular variation at 1.5 sigma.
    ring = []
    for a in np.linspace(0, 2 * math.pi, 24, endpoint=False):
        x = int(round(cx + 1.5 * px_per_sigma * math.cos(a)))
        y = int(round(cy - 1.5 * px_per_sigma * math.sin(a)))
        if 0 <= x < n and 0 <= y < n:
            ring.append(float(tile[y, x]))
    angular_cv = float(np.std(ring) / max(abs(np.mean(ring)), 1e-6)) if ring else 9.9

    # Multi-peak count in the local window.
    local = gaussian_filter(tile, 1.0)
    maxima = (local == maximum_filter(local, size=5)) & (local > 0.5 * peak)
    ys, xs = np.where(maxima[max(0, cy - win):cy + win + 1, max(0, cx - win):cx + win + 1])
    n_peaks = int(len(xs))

    # Large-scale linear fabric (0.5 degree patch) — deliberately wider than
    # the 8-pixel gate window.
    half = int(0.25 * 60)
    big = gaussian_filter(tile[max(0, cy - half):cy + half + 1,
                               max(0, cx - half):cx + half + 1], 2.0)
    st = structure_tensor_metrics(big, big.shape[1] // 2, big.shape[0] // 2,
                                  sigma=3.0, radius=max(8, big.shape[0] // 6))

    from seamount_pipeline.gravity import invert_height
    depth = depth_grid.base_depth(lat, lng, half_deg=0.5) or 4000.0
    delta = max(6.0, peak - 4.0)
    height = invert_height(delta, sigma_km * 1000.0, depth)
    if not math.isfinite(height):
        height = 1000.0
    height = max(450.0, min(3000.0, height))

    nearest = cat.index.nearest(lng, lat) if cat.index is not None else None
    cat_km = float(nearest.distance_km) if nearest is not None else None
    cat_name = cat.names[nearest.index] if nearest is not None else None
    cat_h = float(cat.height[nearest.index]) if nearest is not None else None
    ratio = (height / cat_h) if cat_h else None

    return {
        "height_m": round(height),
        "catalog_km": None if cat_km is None else round(cat_km, 1),
        "catalog_name": cat_name,
        "catalog_height_ratio": None if ratio is None else round(ratio, 2),
        "center_ratio": round(center_ratio, 3),
        "radial_decay": round(decays / 8.0, 2),
        "angular_cv": round(angular_cv, 3),
        "n_peaks": n_peaks,
        "large_coherence": round(float(st["coherence"]), 3),
        "large_orientation": round(float(st["orientation_deg"]), 1),
    }


def draw_patch(tile: np.ndarray, lat: float, lng: float, sigma_km: float,
               meta: dict, size: int = 240) -> Image.Image:
    n = tile.shape[0]
    px_per_deg = n / 2.0
    cx = int(round((lng - (lng - 1.0 + 1.0 / 120.0)) * px_per_deg))
    cy = int(round(((lat + 1.0 - 1.0 / 120.0) - lat) * px_per_deg))
    cx = max(0, min(n - 1, cx))
    cy = max(0, min(n - 1, cy))
    span = int(2.2 * max(6, sigma_km / (1.852 * math.cos(math.radians(lat)))))
    span = max(30, min(60, span))
    y0, y1 = max(0, cy - span), min(n, cy + span)
    x0, x1 = max(0, cx - span), min(n, cx + span)
    patch = np.asarray(tile[y0:y1, x0:x1], dtype=float)
    lo, hi = np.percentile(patch, [2, 98])
    rgb = colormap(patch, lo, hi)
    # threshold contour at 12 E
    mask = patch >= 12.0
    edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0)
                    & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
    rgb[edge] = [240, 240, 240]
    img = Image.fromarray(rgb).resize((size, size), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(img)
    cxp = int((cx - x0) / max(1, x1 - x0) * size)
    cyp = int((cy - y0) / max(1, y1 - y0) * size)
    draw.line([(cxp - 6, cyp), (cxp + 6, cyp)], fill=(0, 255, 255), width=2)
    draw.line([(cxp, cyp - 6), (cxp, cyp + 6)], fill=(0, 255, 255), width=2)
    return img


def main() -> None:
    rows = list(csv.DictReader(open(LABELS_DIR / "review_queue.csv", encoding="utf-8")))
    cat = SioCatalog()
    reader = VggReader()
    depth_grid = DepthGrid()
    out = []
    images = []
    for i, r in enumerate(rows, 1):
        lat, lng = float(r["lat"]), float(r["lng"])
        tile = reader.read(lat, lng, deg=2.0)
        if tile is None:
            continue
        f = {
            "r2": float(r["r2"]), "center_fraction": float(r["center_fraction"]),
            "aspect": float(r["aspect"]), "coherence": float(r["coherence"]),
            "circularity": float(r["circularity"]), "snr": float(r["snr"]),
            "area": float(r["area_km2"]),
        }
        area = max(1.0, float(r["area_km2"]))
        sigma_km = max(1.2, min(10.0, math.sqrt(area / math.pi) / 1.5))
        m = metrics(tile, lat, lng, sigma_km, cat, depth_grid, f)
        row = dict(r)
        row.update(m)
        row["label"] = ""
        row["label_source"] = ""
        out.append(row)
        img = draw_patch(tile, lat, lng, sigma_km, m)
        images.append((i, r, img, m))
        if i % 15 == 0:
            print(f"  {i}/{len(rows)}", flush=True)

    evidence = LABELS_DIR / "evidence.csv"
    fields = list(out[0].keys())
    with evidence.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    # Contact sheets: 4 x 5 = 20 per sheet.
    per = 20
    cols, rows_n = 4, 5
    tile_px = 240
    label_h = 42
    font = ImageFont.load_default(size=16)
    for s in range(0, len(images), per):
        batch = images[s:s + per]
        sheet = Image.new("RGB", (cols * tile_px, rows_n * (tile_px + label_h)), (12, 14, 20))
        draw = ImageDraw.Draw(sheet)
        for j, (idx, r, img, m) in enumerate(batch):
            cx = (j % cols) * tile_px
            cy = (j // cols) * (tile_px + label_h)
            sheet.paste(img, (cx, cy))
            short = (r.get("feature_id") or "")[3:11]
            text = f"#{idx} {short} {r['province'][:18]} conf {float(r['confidence']):.2f}"
            draw.text((cx + 4, cy + tile_px + 4), text, fill=(220, 230, 240), font=font)
            text2 = f"r2 {float(r['r2']):.2f} ctr {float(r['center_fraction']):.2f} asp {float(r['aspect']):.1f} coh {float(r['coherence']):.2f}"
            draw.text((cx + 4, cy + tile_px + 20), text2, fill=(150, 165, 180), font=font)
        path = SHEETS_DIR / f"sheet_{s // per + 1}.png"
        sheet.save(path)
        print(f"wrote {path}")

    print(f"wrote {evidence}")


if __name__ == "__main__":
    main()
