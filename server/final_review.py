"""Final review set: 53 strong Tier A + 27 NCEI Tier B+.

Renders every row, flags shelf/linear/edge/complex cases, and writes a decision
CSV.  The direct-summit check uses NCEI multibeam (direct) and GEBCO TID at the
candidate; rows without either are marked for a single-beam transit.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from seamount_pipeline.dedup import CatalogIndex

from .sonar_confirm import ncei_patch
from .sonar_review import render
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
OUT = DATA_DIR / "review" / "final"
OUT.mkdir(parents=True, exist_ok=True)


def load_csv(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def gebco():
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
        lon.append(float(x)); lat.append(float(y))
        names.append((f.get("properties") or {}).get("NAME") or "")
    return CatalogIndex(lon, lat), names


def main() -> None:
    a = [r for r in load_csv(CAND / "tier_a_review.csv") if r["priority"] == "strong"]
    b = [r for r in load_csv(CAND / "tier_b_sonar.csv") if r["provider"] == "ncei"]
    seen = set()
    rows = []
    for src, items in (("A", a), ("B+", b)):
        for r in items:
            if r["feature_id"] in seen:
                continue
            seen.add(r["feature_id"])
            rows.append({**r, "source": src})
    print(f"{len(rows)} final-review rows ({len(a)} A strong, {len(b)} B+ NCEI)", flush=True)

    gidx = gebco()
    for i, r in enumerate(rows):
        lat, lng = float(r["lat"]), float(r["lng"])
        base = float(r.get("sonar_base_m") or 0)
        relief = float(r.get("sonar_relief_m") or 0)
        aspect = float(r.get("shape_aspect") or r.get("aspect") or 9)
        radius = float(r.get("shape_radius_km") or r.get("radius_km") or 0)
        offset = float(r.get("shape_offset") or r.get("sonar_offset_deg") or 9)
        provider = r.get("sonar_provider") or r.get("provider") or ""
        valid = float(r.get("sonar_valid") or (1.0 if r.get("source") == "B+" else 0))
        gap = float(r.get("catalog_gap_km") or 0)
        tid = float(r.get("tid_direct") or 0)
        dem = float(r.get("dem_relief_m") or 0)
        mag = float(r.get("mag_ptp_nt") or 0)
        coherence = float(r.get("coherence") or 0)
        name = ""
        name_km = None
        if gidx:
            idx, names = gidx
            try:
                n = idx.nearest(lng, lat)
                name_km = round(float(n.distance_km), 1)
                name = names[n.index]
            except Exception:
                pass
        shelf = base < 1500
        linear = coherence > 0.65 and aspect > 1.8
        edge = valid < 0.3
        complex_shape = aspect > 1.8 or radius < 1.5
        direct = "ncei_multibeam" if provider == "ncei" else ("tid_direct" if tid >= 0.2 else "none")
        auto = "survivor" if (base >= 1500 and not linear and not complex_shape and offset <= 0.06
                              and gap >= 20 and relief >= 300 and direct != "none") else "review"
        rows[i] = {
            **r,
            "gebco_name": name, "gebco_km": name_km,
            "shelf": shelf, "linear": linear, "edge": edge,
            "direct_summit": direct, "auto": auto,
        }

    fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
    with (CAND / "final_review.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader(); w.writerows(rows)

    font = ImageFont.load_default(size=15)
    imgs = []
    for i, r in enumerate(rows, 1):
        try:
            arr = ncei_patch(float(r["lat"]), float(r["lng"]))
            meta = {"base_m": float(r["sonar_base_m"] or 0), "relief_m": float(r["sonar_relief_m"] or 0)}
            imgs.append((i, r, render(arr, meta, size=280)))
        except Exception:
            continue
    cols, rr, px, lh = 5, 4, 280, 44
    for s in range(0, len(imgs), 20):
        batch = imgs[s:s + 20]
        sheet = Image.new("RGB", (cols * px, rr * (px + lh)), (12, 14, 20))
        d = ImageDraw.Draw(sheet)
        for j, (idx, r, img) in enumerate(batch):
            x, y = (j % cols) * px, (j // cols) * (px + lh)
            sheet.paste(img, (x, y))
            d.text((x + 3, y + px + 2),
                   f"#{idx} {r['feature_id'][3:11]} {r['source']} {r['auto']}",
                   fill=(230, 235, 245), font=font)
            d.text((x + 3, y + px + 19),
                   f"rel {float(r['sonar_relief_m'] or 0):.0f} base {float(r['sonar_base_m'] or 0):.0f} asp {float(r.get('shape_aspect') or 0):.1f} off {float(r.get('shape_offset') or 0):.2f}",
                   fill=(160, 175, 190), font=font)
        p = OUT / f"final_{s // 20 + 1}.png"
        sheet.save(p)
        print(f"wrote {p}")

    from collections import Counter
    print(Counter(r["auto"] for r in rows))
    print(f"wrote {CAND / 'final_review.csv'}")


if __name__ == "__main__":
    main()
