"""Audit the Tier-A candidates and build a review packet.

For every Tier-A row: join the ocean-scan morphology, GEBCO gazetteer proximity,
sonar/TID/DEM/magnetic evidence, and flag shelf/linear/catalog-offset cases.
Also renders sonar patches for the highest-priority rows.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from seamount_pipeline.dedup import CatalogIndex

from .sonar_confirm import gmrt_patch, ncei_patch
from .sonar_review import render
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
REVIEW = DATA_DIR / "review" / "tier_a"
REVIEW.mkdir(parents=True, exist_ok=True)


def load_scan():
    out = {}
    p = CAND / "ocean_scan.jsonl"
    if not p.exists():
        return out
    for line in p.open(encoding="utf-8", errors="ignore"):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        out[r.get("feature_id")] = r
    return out


def gebco_index():
    p = DATA_DIR / "catalogs" / "gebco_names.geojson"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    lon, lat, names = [], [], []
    for f in d.get("features", []):
        g = f.get("geometry") or {}
        if g.get("type") != "Point":
            continue
        x, y = g.get("coordinates", [None, None])[:2]
        if x is None or y is None:
            continue
        lon.append(float(x))
        lat.append(float(y))
        names.append((f.get("properties") or {}).get("NAME") or "")
    return CatalogIndex(lon, lat), names


def main() -> None:
    import sqlite3
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row

    def ev(fid, stage):
        r = con.execute(
            "SELECT payload FROM evidence WHERE feature_id=? AND stage=? ORDER BY fetched_at DESC LIMIT 1",
            (fid, stage),
        ).fetchone()
        return json.loads(r["payload"]) if r else {}

    scan = load_scan()
    gidx = gebco_index()
    rows = con.execute("SELECT * FROM candidates WHERE tier='A' ORDER BY score DESC").fetchall()

    out = []
    for r in rows:
        fid = r["feature_id"]
        f = scan.get(fid, {})
        son = ev(fid, "sonar")
        tid = ev(fid, "tid")
        dem = ev(fid, "dem")
        mag = ev(fid, "mag")
        shape = ev(fid, "shape")
        base = son.get("base_m") or dem.get("base_m")
        shelf = base is not None and float(base) < 1000
        linear = float(f.get("coherence") or 0) > 0.65 and float(f.get("aspect") or 1) > 1.8
        gebco_km = None
        gebco_name = ""
        if gidx is not None:
            idx, names = gidx
            try:
                n = idx.nearest(float(r["lng"]), float(r["lat"]))
                gebco_km = round(float(n.distance_km), 1)
                gebco_name = names[n.index]
            except Exception:
                pass
        provider = son.get("provider") or ""
        valid = float(son.get("valid_fraction") or 0)
        shape_ok = bool(shape) and float(shape.get("aspect") or 9) <= 1.8 and float(shape.get("radius_km") or 0) >= 1.5
        strong = (provider == "ncei" and valid >= 0.3 and not shelf and not linear
                  and shape_ok and (r["catalog_km"] or 0) >= 20)
        priority = "strong" if strong else ("deprioritize" if (shelf or linear) else "review")
        out.append({
            "feature_id": fid, "lat": r["lat"], "lng": r["lng"],
            "height_m": r["height"], "catalog_gap_km": None if r["catalog_km"] is None else round(float(r["catalog_km"]), 1),
            "score": r["score"], "priority": priority,
            "sonar_provider": provider, "sonar_relief_m": son.get("relief_m"),
            "sonar_base_m": base, "sonar_offset_deg": son.get("peak_offset_deg"),
            "sonar_valid": son.get("valid_fraction"),
            "tid_direct": tid.get("tid_direct_fraction"),
            "shape_aspect": shape.get("aspect"), "shape_components": shape.get("components"),
            "shape_radius_km": shape.get("radius_km"), "shape_offset": shape.get("peak_offset_deg"),
            "dem_relief_m": dem.get("relief_m"), "mag_ptp_nt": mag.get("ptp_nt"),
            "coherence": f.get("coherence"), "aspect": f.get("aspect"),
            "r2": f.get("r2"), "shelf": shelf, "linear": linear,
            "gebco_name": gebco_name, "gebco_km": gebco_km,
        })

    fields = list(out[0].keys())
    with (CAND / "tier_a_review.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    # Contact sheets for the strongest 40 (NCEI first).
    order = sorted(out, key=lambda x: (x["priority"] != "strong", x["sonar_provider"] != "ncei", -(x["score"] or 0)))
    imgs = []
    for i, x in enumerate(order[:40], 1):
        try:
            if x["sonar_provider"] == "ncei":
                arr = ncei_patch(float(x["lat"]), float(x["lng"]))
            else:
                arr, _ = gmrt_patch(float(x["lat"]), float(x["lng"]))
            meta = {"base_m": x["sonar_base_m"] or 0, "relief_m": x["sonar_relief_m"] or 0}
            imgs.append((i, x, render(arr, meta)))
        except Exception:
            continue
    font = ImageFont.load_default(size=16)
    cols, rows_n, px, lh = 4, 5, 300, 46
    for s in range(0, len(imgs), 20):
        batch = imgs[s:s + 20]
        sheet = Image.new("RGB", (cols * px, rows_n * (px + lh)), (12, 14, 20))
        d = ImageDraw.Draw(sheet)
        for j, (idx, x, img) in enumerate(batch):
            cx, cy = (j % cols) * px, (j // cols) * (px + lh)
            sheet.paste(img, (cx, cy))
            d.text((cx + 4, cy + px + 3),
                   f"#{idx} {x['feature_id'][3:11]} {x['priority']} {x['sonar_provider']}",
                   fill=(230, 235, 245), font=font)
            d.text((cx + 4, cy + px + 21),
                   f"rel {x['sonar_relief_m']:.0f} base {x['sonar_base_m']:.0f} gap {x['catalog_gap_km']:.0f}",
                   fill=(160, 175, 190), font=font)
        p = REVIEW / f"sheet_{s // 20 + 1}.png"
        sheet.save(p)
        print(f"wrote {p}")

    from collections import Counter
    print(Counter(x["priority"] for x in out))
    print(f"wrote {CAND / 'tier_a_review.csv'} ({len(out)} rows)")


if __name__ == "__main__":
    main()
