"""Shape review for the 152 sonar-confirmed candidates.

Refetches the sonar patch, measures the shallow edifice component (aspect,
connected components, radius) and writes contact sheets.  The goal is to move
from "there is >300 m of relief somewhere in the patch" to "there is one
coherent, near-circular edifice at the candidate."
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, label

from .sonar_confirm import gmrt_patch, ncei_patch
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
OUT = DATA_DIR / "labels" / "sonar_sheets"
OUT.mkdir(parents=True, exist_ok=True)


def colormap(values, lo, hi):
    t = np.clip((values - lo) / max(hi - lo, 1e-6), 0, 1)
    stops = np.array([[0, 5, 10, 35], [0.35, 0, 120, 220], [0.5, 8, 8, 18],
                      [0.65, 225, 80, 20], [1, 255, 255, 190]])
    out = np.zeros(values.shape + (3,), np.uint8)
    for i in range(4):
        a, b = stops[i], stops[i + 1]
        m = (t >= a[0]) & (t <= b[0])
        if not np.any(m):
            continue
        f = (t[m] - a[0]) / max(b[0] - a[0], 1e-6)
        for c in range(3):
            out[m, c] = (a[c + 1] + f * (b[c + 1] - a[c + 1])).astype(np.uint8)
    return out


def shape_metrics(arr, lat, lng, half=0.15):
    valid = np.isfinite(arr) & (arr < 0)
    if valid.mean() < 0.05:
        return None
    rows, cols = arr.shape
    yy, xx = np.mgrid[0:rows, 0:cols]
    cy, cx = (rows - 1) / 2, (cols - 1) / 2
    dy = (yy - cy) / max(1, rows - 1) * 2 * half
    dx = (xx - cx) / max(1, cols - 1) * 2 * half
    rad = np.sqrt(dx * dx + dy * dy)
    ring = valid & (rad >= 0.6 * half) & (rad <= 0.95 * half)
    if ring.sum() < 20:
        ring = valid
    base = float(np.median(-arr[ring]))
    depth = np.where(valid, -arr, np.inf)
    peak = float(depth.min())
    relief = base - peak
    if relief <= 0:
        return None
    shallow = valid & (depth <= base - 0.5 * relief)
    lab, n = label(shallow)
    if n == 0:
        return None
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    k = int(np.argmax(sizes))
    comp = lab == k
    area_px = int(comp.sum())
    ys, xs = np.where(comp)
    if len(xs) < 10:
        return None
    mx, my = xs.mean(), ys.mean()
    cov = np.cov(np.vstack([xs - mx, ys - my]))
    ev = np.linalg.eigvalsh(cov)
    ev = np.clip(ev, 1e-6, None)
    aspect = float(math.sqrt(ev[1] / ev[0]))
    # pixel size in km
    px_km = 2 * half * 111.0 / rows
    radius_km = math.sqrt(area_px * px_km * px_km / math.pi)
    peak_idx = np.unravel_index(np.argmin(depth), depth.shape)
    off = math.hypot((peak_idx[0] - cy) / rows * 2 * half,
                     (peak_idx[1] - cx) / cols * 2 * half)
    return {
        "base_m": round(base, 1), "summit_m": round(peak, 1),
        "relief_m": round(relief, 1), "aspect": round(aspect, 2),
        "components": int(n), "radius_km": round(radius_km, 1),
        "peak_offset_deg": round(off, 3), "area_px": area_px,
        "valid_fraction": round(float(valid.mean()), 3),
    }


def render(arr, meta, size=300):
    valid = np.isfinite(arr) & (arr < 0)
    lo, hi = np.percentile(-arr[valid], [2, 98]) if valid.any() else (0, 1)
    rgb = colormap(-arr, lo, hi)
    img = Image.fromarray(rgb).resize((size, size), Image.Resampling.BILINEAR)
    d = ImageDraw.Draw(img)
    base, relief = meta["base_m"], meta["relief_m"]
    thr = base - 0.5 * relief
    mask = valid & (-arr >= thr)
    edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0)
                    & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
    ys, xs = np.where(edge)
    for y, x in zip(ys[::4], xs[::4]):
        d.point((int(x / arr.shape[1] * size), int(y / arr.shape[0] * size)), fill=(255, 255, 255))
    c = size // 2
    d.line([(c - 8, c), (c + 8, c)], fill=(0, 255, 255), width=2)
    d.line([(c, c - 8), (c, c + 8)], fill=(0, 255, 255), width=2)
    return img


def main():
    rows = []
    with open(CAND / "sonar_confirmed.jsonl", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if (r.get("sonar_check") or {}).get("sonar_status") != "sonar_confirmed":
                continue
            rows.append(r)
    print(f"reviewing {len(rows)} confirmed candidates", flush=True)

    out = []
    imgs = []
    for i, r in enumerate(rows, 1):
        lat, lng = float(r["lat"]), float(r["lng"])
        sc = r.get("sonar_check") or {}
        provider = sc.get("provider")
        try:
            if provider == "ncei":
                arr = ncei_patch(lat, lng)
            else:
                arr, _ = gmrt_patch(lat, lng)
        except Exception:
            continue
        m = shape_metrics(arr, lat, lng)
        if m is None:
            continue
        m.update({
            "feature_id": r.get("feature_id"), "lat": lat, "lng": lng,
            "gravity_height_m": float(r.get("height") or 0),
            "catalog_km": (r.get("sdust_match") or {}).get("distance_km"),
            "provider": provider, "confidence": r.get("confidence"),
        })
        m["relief_ratio"] = round(m["relief_m"] / max(m["gravity_height_m"], 1), 2)
        m["quality"] = round(
            min(1.0, m["relief_m"] / 1000.0)
            * min(1.0, 2.0 / max(1.0, m["aspect"]))
            * (1.0 if m["components"] <= 1 else 0.5)
            * min(1.0, 0.05 / max(0.01, m["peak_offset_deg"])),
            3,
        )
        out.append(m)
        imgs.append((len(out), m, render(arr, m)))
        if i % 25 == 0:
            print(f"  {i}/{len(rows)}", flush=True)

    out.sort(key=lambda m: -m["quality"])
    with open(CAND / "sonar_review.jsonl", "w", encoding="utf-8") as fh:
        for m in out:
            fh.write(json.dumps(m, separators=(",", ":")) + "\n")

    font = ImageFont.load_default(size=16)
    cols, rr = 4, 5
    px, lh = 300, 46
    for s in range(0, len(imgs), 20):
        batch = imgs[s:s + 20]
        sheet = Image.new("RGB", (cols * px, rr * (px + lh)), (12, 14, 20))
        d = ImageDraw.Draw(sheet)
        for j, (idx, m, img) in enumerate(batch):
            x, y = (j % cols) * px, (j // cols) * (px + lh)
            sheet.paste(img, (x, y))
            d.text((x + 4, y + px + 3),
                   f"#{idx} {m['feature_id'][3:11]} h {m['gravity_height_m']:.0f} rel {m['relief_m']:.0f}",
                   fill=(230, 235, 245), font=font)
            d.text((x + 4, y + px + 21),
                   f"asp {m['aspect']:.2f} comp {m['components']} rad {m['radius_km']:.1f} off {m['peak_offset_deg']:.2f}",
                   fill=(160, 175, 190), font=font)
        path = OUT / f"sheet_{s // 20 + 1}.png"
        sheet.save(path)
        print(f"wrote {path}")

    print(f"wrote {CAND / 'sonar_review.jsonl'}")


if __name__ == "__main__":
    main()
