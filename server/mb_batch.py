"""Batch MB-System processing for high-value Tier-B track leads.

For each candidate in the raw-survey queue:
  * fetch the NCEI survey page
  * download its raw MBES files
  * detect the MB-System format
  * grid a 0.5-degree window around the candidate
  * measure relief / offset / valid coverage

Results are cached in JSONL so the batch can resume.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import shutil
import subprocess
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

from .mb_process import measure_xyz
from .state import DATA_DIR

CAND = DATA_DIR / "candidates"
RAW = DATA_DIR / "raw_mbes"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.5)"}


def _get(url: str, timeout: float = 30.0) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _run(cmd: list[str], cwd: Path, timeout: float = 300.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def survey_name(url: str) -> str:
    return url.rstrip("/").split("/")[-1].replace("_mb.html", "")


def raw_links(page_url: str) -> list[str]:
    try:
        html = _get(page_url).decode("utf-8", errors="ignore")
    except Exception:
        return []
    links = re.findall(r'href="([^"]+)"', html, re.I)
    out = []
    for u in links:
        if "/MB/" not in u:
            continue
        low = u.lower()
        if low.endswith((".xml", ".jpg", ".jpeg", ".png", ".pdf", ".txt", ".rtf", ".ps")):
            continue
        out.append(u)
    return sorted(set(out))


def _probe_format(fmt: int, path: Path, cwd: Path) -> int | None:
    """Return the record count if this format parses to plausible coordinates."""
    try:
        r = _run(["mbinfo", f"-F{fmt}", "-I", str(path)], cwd, timeout=60)
    except Exception:
        return None
    out = r.stdout or ""

    def num(label: str) -> float | None:
        m = re.search(rf"{label}:\s+(-?[\d.]+)", out)
        return float(m.group(1)) if m else None

    rec = re.search(r"Number of Records:\s+(\d+)", out)
    if not rec or int(rec.group(1)) < 100:
        return None
    lon0, lon1 = num("Minimum Longitude"), num("Maximum Longitude")
    lat0, lat1 = num("Minimum Latitude"), num("Maximum Latitude")
    dep0, dep1 = num("Minimum Depth"), num("Maximum Depth")
    hours = num("Total Time")
    year = re.search(r"Time:\s+\d+\s+\d+\s+(\d{4})", out)
    if None in (lon0, lon1, lat0, lat1, dep0, dep1):
        return None
    if not (-360 <= lon0 <= 360 and -360 <= lon1 <= 360):
        return None
    if not (-90 <= lat0 <= 90 and -90 <= lat1 <= 90):
        return None
    if lat1 < lat0 or lon1 < lon0:
        return None
    if not (0 <= dep0 <= 12000 and 0 <= dep1 <= 12000):
        return None
    if dep1 - dep0 > 11000:  # raw 16-bit garbage, e.g. 1..32766
        return None
    if lon1 - lon0 > 90 or lat1 - lat0 > 90:
        return None
    if hours is not None and not (0 < hours < 100000):
        return None
    if year and not (1950 <= int(year.group(1)) <= 2027):
        return None
    return int(rec.group(1))


def detect_format(survey_dir: Path, first: Path) -> int | None:
    """Detect the MB-System format and reject parsers that emit garbage."""
    hint = None
    m = re.search(r"\.(?:mb|m)?(\d{2})", first.name)
    if m:
        hint = int(m.group(1))
    order = [32, 24, 22, 23, 25, 26, 11, 16, 31, 41, 42, 15, 33, 58, 59, 57, 94, 93, 51, 52, 71, 72, 56]
    if hint in order:
        order.remove(hint)
        order.insert(0, hint)
    best = None
    for fmt in order:
        n = _probe_format(fmt, first, survey_dir)
        if n and (best is None or n > best[1]):
            best = (fmt, n)
        if hint == fmt and n:
            return fmt
    return best[0] if best else None


def _decompress(folder: Path) -> None:
    for p in folder.glob("*.gz"):
        out = p.with_suffix("")
        if out.exists():
            continue
        try:
            with gzip.open(p, "rb") as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        except Exception:
            continue



def download_survey(page_url: str, folder: Path, max_files: int, max_mb: int) -> tuple[list[Path], str]:
    links = raw_links(page_url)
    if not links:
        return [], "no raw MB links"
    if len(links) > max_files:
        return [], f"{len(links)} files > {max_files}"
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    total = 0
    for u in links:
        p = folder / u.rstrip("/").split("/")[-1]
        if not p.exists() or p.stat().st_size == 0:
            try:
                data = _get(u, timeout=180)
            except Exception:
                continue
            total += len(data)
            if total > max_mb * 1024 * 1024:
                return [], f"download exceeds {max_mb} MB"
            p.write_bytes(data)
        files.append(p)
    if not files:
        return [], "no downloadable raw files"
    _decompress(folder)
    resolved = []
    for p in files:
        q = p.with_suffix("") if p.suffix == ".gz" else p
        if q.exists() and q.stat().st_size > 0:
            resolved.append(q)
    if not resolved:
        return [], "no decompressed raw files"
    return resolved, ""


def process_survey(page_url: str, rows: list[dict], cache: dict[str, dict],
                   cache_path: Path, max_files: int, max_mb: int,
                   retry: set[str] | None = None) -> list[dict]:
    name = survey_name(page_url)
    folder = RAW / name
    files, err = download_survey(page_url, folder, max_files, max_mb)
    if err:
        return [{**r, "survey": name, "status": "error", "error": err} for r in rows]
    fmt = detect_format(folder, files[0])
    if fmt is None:
        return [{**r, "survey": name, "status": "error", "error": "format not detected"} for r in rows]

    datalist = folder / "batch.mb-1"
    datalist.write_text("\n".join(f"{p.resolve()} {fmt} 1.0" for p in files) + "\n")
    # Verify the list parses.
    try:
        r = _run(["mbinfo", "-I", str(datalist.resolve())], folder, timeout=120)
        if r.returncode != 0:
            return [{**r0, "survey": name, "status": "error", "error": "mbinfo failed"}
                    for r0 in rows]
    except Exception as exc:
        return [{**r0, "survey": name, "status": "error", "error": repr(exc)[:100]}
                for r0 in rows]

    out = []
    retry = retry or set()
    for row in rows:
        fid = row["feature_id"]
        if fid in cache and cache[fid].get("status") not in retry:
            out.append(cache[fid])
            continue
        lat, lng = float(row["lat"]), float(row["lng"])
        half = 0.30
        base = folder / f"grid_{fid}"
        region = f"{lng - half}/{lng + half}/{lat - half}/{lat + half}"
        res = {
            "feature_id": fid, "survey": name, "platform": row.get("platform", ""),
            "nearest_track_km": row.get("nearest_track_km"), "file_count": row.get("file_count"),
            "format": fmt, "status": "no_data", "error": "", "reason": "",
            "relief_m": None, "relief_ratio": None, "peak_offset_km": None,
            "valid_fraction": None, "base_m": None, "summit_m": None,
        }
        try:
            g = _run(["mbgrid", "-I", str(datalist.resolve()), "-O", str(base.resolve()),
                      "-R", region, "-E", "100", "-A2", "-N"], folder, timeout=600)
            grid = next(iter(sorted(folder.glob(f"grid_{fid}.*"))), None)
            if g.returncode != 0 or grid is None:
                res["error"] = (g.stdout or g.stderr or "").strip()[-120:]
                cache[fid] = res
                out.append(res)
                continue
            xyz = folder / f"grid_{fid}.xyz"
            with xyz.open("w") as fh:
                subprocess.run(["gmt", "grd2xyz", str(grid.resolve()), "-s"],
                               cwd=folder, check=True, stdout=fh, stderr=subprocess.STDOUT)
            m = measure_xyz(xyz, lat, lng, float(row.get("height_m") or 0))
            res.update(m)
        except Exception as exc:
            res["error"] = repr(exc)[:120]
        cache[fid] = res
        with cache_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(res, separators=(",", ":"), default=str) + "\n")
        out.append(res)
        print(f"  {fid} {name} fmt{fmt} {res.get('status')} "
              f"relief={res.get('relief_m')} off={res.get('peak_offset_km')}", flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-track-km", type=float, default=5.0)
    ap.add_argument("--min-score", type=float, default=0.75)
    ap.add_argument("--min-gap-km", type=float, default=20.0)
    ap.add_argument("--max-file-count", type=int, default=200)
    ap.add_argument("--max-surveys", type=int, default=40)
    ap.add_argument("--skip-surveys", type=int, default=0)
    ap.add_argument("--max-files", type=int, default=150)
    ap.add_argument("--max-mb", type=int, default=1500)
    ap.add_argument("--retry", default="", help="comma list of statuses to re-process, e.g. no_data,error")
    ap.add_argument("--only-cached", action="store_true", help="process only surveys already on disk")
    ap.add_argument("--cache", default=str(CAND / "mb_batch_results.jsonl"))
    ap.add_argument("--out", default=str(CAND / "mb_batch_results.csv"))
    args = ap.parse_args()

    rows = list(csv.DictReader((CAND / "raw_survey_queue_b.csv").open(encoding="utf-8")))

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    picked = []
    for r in rows:
        n, s, g, fc = (num(r.get("nearest_track_km")), num(r.get("score")),
                       num(r.get("catalog_gap_km")), num(r.get("file_count")))
        if n is not None and n <= args.max_track_km and s is not None and s >= args.min_score \
                and g is not None and g >= args.min_gap_km and fc is not None and fc <= args.max_file_count:
            picked.append(r)
    picked.sort(key=lambda r: (-float(r.get("score") or 0), float(r.get("nearest_track_km") or 99)))
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in picked:
        groups[r.get("download_url") or ""].append(r)
    urls = [u for u in groups if u]
    if args.only_cached:
        urls = [u for u in urls if (RAW / survey_name(u)).exists()]
    urls = urls[args.skip_surveys: args.skip_surveys + args.max_surveys]
    retry = {s.strip() for s in args.retry.split(",") if s.strip()}
    print(f"{len(picked)} candidates in {len(groups)} surveys; processing {len(urls)}", flush=True)

    cache: dict[str, dict] = {}
    cache_path = Path(args.cache)
    if cache_path.exists():
        for line in cache_path.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
                cache[r["feature_id"]] = r
            except Exception:
                continue

    results = []
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {survey_name(url)}", flush=True)
        process_survey(url, groups[url], cache, cache_path,
                       args.max_files, args.max_mb, retry)

    results = list(cache.values())

    fields = ["feature_id", "survey", "platform", "nearest_track_km", "file_count", "format",
              "status", "base_m", "summit_m", "relief_m", "relief_ratio", "peak_offset_km",
              "valid_fraction", "error", "reason"]
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    confirmed = [r for r in results if r.get("status") == "sonar_confirmed"]
    print(f"wrote {args.out}: {len(results)} candidates, {len(confirmed)} confirmed", flush=True)


if __name__ == "__main__":
    main()
