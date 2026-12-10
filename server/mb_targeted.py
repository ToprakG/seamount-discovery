"""Probe-then-target pull for large NCEI surveys.

A 1,000-file survey cannot be downloaded whole, and time-to-track interpolation
fails on multi-leg cruises. This script instead:

  1. samples 8 evenly spaced files from the survey,
  2. downloads and probes each with mbinfo to get its true bounding box,
  3. picks the probe closest to the candidate,
  4. downloads that file plus two neighbours on each side,
  5. grids the candidate window and measures relief/offset.

Results append to data/candidates/mb_targeted_results.csv.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import subprocess
import urllib.request
from pathlib import Path

from .mb_batch import _decompress, _get, _run, detect_format, raw_links, survey_name
from .mb_process import measure_xyz

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
RAW = ROOT / "data" / "raw_mbes"
QUEUE = CAND / "raw_queue_v2.csv"
OUT = CAND / "mb_targeted_results.csv"


def hav(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def bbox_of(folder: Path, path: Path) -> tuple | None:
    fmt = detect_format(folder, path)
    if fmt is None:
        return None
    try:
        r = _run(["mbinfo", f"-F{fmt}", "-I", str(path)], folder, timeout=60)
    except Exception:
        return None
    out = r.stdout or ""

    def num(label):
        m = re.search(rf"{label}:\s+(-?[\d.]+)", out)
        return float(m.group(1)) if m else None

    vals = (num("Minimum Longitude"), num("Maximum Longitude"),
            num("Minimum Latitude"), num("Maximum Latitude"))
    if any(v is None for v in vals):
        return None
    lon0, lon1, lat0, lat1 = vals
    if not (-360 <= lon0 <= 360 and -360 <= lon1 <= 360):
        return None
    if not (-90 <= lat0 <= 90 and -90 <= lat1 <= 90):
        return None
    return (lon0, lon1, lat0, lat1, fmt)


def bbox_km(lat: float, lng: float, b: tuple) -> float:
    lon0, lon1, lat0, lat1, _ = b
    dlon = max(lon0 - lng, 0.0, lng - lon1) * 111.0 * math.cos(math.radians(lat))
    dlat = max(lat0 - lat, 0.0, lat - lat1) * 111.0
    return math.hypot(dlon, dlat)


def probe_indices(n: int, k: int) -> list[int]:
    if n <= k:
        return list(range(n))
    return sorted({round(i * (n - 1) / (k - 1)) for i in range(k)})


def fetch(urls: list[str], folder: Path, cap_mb: float) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    total = 0
    for u in urls:
        p = folder / u.rsplit("/", 1)[-1]
        if not p.exists() or p.stat().st_size == 0:
            data = _get(u, timeout=300)
            total += len(data)
            if total > cap_mb * 1024 * 1024:
                break
            p.write_bytes(data)
        paths.append(p)
    _decompress(folder)
    out = []
    for p in paths:
        q = p.with_suffix("") if p.suffix == ".gz" else p
        if q.exists() and q.stat().st_size > 0:
            out.append(q)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--probes", type=int, default=8)
    ap.add_argument("--neighbours", type=int, default=2)
    ap.add_argument("--max-mb", type=float, default=600.0)
    args = ap.parse_args()

    queue = [r for r in csv.DictReader(QUEUE.open()) if r["action"] == "targeted_pull"]
    queue.sort(key=lambda r: -float(r.get("priority") or 0))
    cache = set()
    if OUT.exists():
        for r in csv.DictReader(OUT.open()):
            cache.add(r["feature_id"])
    todo = [r for r in queue if r["feature_id"] not in cache][: args.limit]
    print(f"{len(queue)} targeted rows; {len(cache)} cached; {len(todo)} to run", flush=True)

    fields = ["feature_id", "survey", "platform", "file_count", "method", "files_used",
              "status", "relief_m", "peak_offset_km", "valid_fraction", "reason", "error"]
    new = not OUT.exists()
    fh = OUT.open("a", newline="", encoding="utf-8")
    w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
    if new:
        w.writeheader()

    for row in todo:
        fid = row["feature_id"]
        url = row["download_url"]
        lat, lng = float(row["lat"]), float(row["lng"])
        height = float(row["height_m"] or 0)
        name = survey_name(url)
        folder = RAW / name
        rec = {"feature_id": fid, "survey": name, "platform": row.get("platform", ""),
               "file_count": row.get("file_count"), "method": "probe", "files_used": 0,
               "status": "no_data", "relief_m": None, "peak_offset_km": None,
               "valid_fraction": None, "reason": "", "error": ""}
        try:
            links = raw_links(url)
            if not links:
                rec["reason"] = "no raw links"
                raise RuntimeError(rec["reason"])
            idxs = probe_indices(len(links), args.probes)
            probes = [links[i] for i in idxs]
            files = fetch(probes, folder, args.max_mb)
            best = None
            for p, idx in zip(files, idxs):
                b = bbox_of(folder, p)
                if b is None:
                    continue
                d = bbox_km(lat, lng, b)
                if best is None or d < best[0]:
                    best = (d, idx, b)
            if best is None:
                rec["reason"] = "no probe bbox"
                raise RuntimeError(rec["reason"])
            rec["method"] = f"probe_dist={best[0]:.1f}km"
            if best[0] > 80.0:
                rec["reason"] = f"nearest probe {best[0]:.0f} km away"
                raise RuntimeError(rec["reason"])
            i = best[1]
            lo = max(0, i - args.neighbours)
            hi = min(len(links), i + args.neighbours + 1)
            selected = links[lo:hi]
            files = fetch(selected, folder, args.max_mb)
            rec["files_used"] = len(files)
            if not files:
                rec["reason"] = "no files after fetch"
                raise RuntimeError(rec["reason"])
            fmt = best[2][4]
            datalist = folder / f"target_{fid}.mb-1"
            lines = [f"{p.resolve()} {fmt} 1.0" for p in files]
            datalist.write_text("\n".join(lines) + "\n")
            if datalist.stat().st_size == 0:
                rec["reason"] = "empty datalist"
                raise RuntimeError(rec["reason"])
            base = folder / f"target_{fid}"
            region = f"{lng - 0.30}/{lng + 0.30}/{lat - 0.30}/{lat + 0.30}"
            g = _run(["mbgrid", "-I", str(datalist.resolve()), "-O", str(base.resolve()),
                      "-R", region, "-E", "100", "-A2", "-N"], folder, timeout=600)
            grid = folder / f"target_{fid}.grd"
            if not grid.exists():
                cands = [p for p in sorted(folder.glob(f"target_{fid}.*"))
                         if p.suffix in (".grd", ".nc")]
                grid = cands[0] if cands else None
            if g.returncode != 0 or grid is None:
                rec["reason"] = "mbgrid failed"
                raise RuntimeError(rec["reason"])
            xyz = folder / f"target_{fid}.xyz"
            with xyz.open("w") as out:
                subprocess.run(["gmt", "grd2xyz", str(grid.resolve()), "-s"],
                               cwd=folder, check=True, stdout=out, stderr=subprocess.DEVNULL)
            m = measure_xyz(xyz, lat, lng, height)
            rec.update({
                "status": m.get("status", "no_data"),
                "relief_m": m.get("relief_m"),
                "peak_offset_km": m.get("peak_offset_km"),
                "valid_fraction": m.get("valid_fraction"),
                "reason": m.get("reason", ""),
            })
        except Exception as exc:
            if not rec["reason"]:
                rec["error"] = repr(exc)[:160]
        w.writerow(rec)
        fh.flush()
        print(f"  {fid} {name} {rec['status']} relief={rec['relief_m']} "
              f"off={rec['peak_offset_km']} {rec['method']} files={rec['files_used']} "
              f"{rec['reason']}", flush=True)

    fh.close()


if __name__ == "__main__":
    main()
