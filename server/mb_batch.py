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


def detect_format(survey_dir: Path, first: Path) -> int | None:
    for fmt in (32, 16, 31, 41, 42, 11, 12, 13, 14, 15, 33):
        try:
            r = _run(["mbinfo", f"-F{fmt}", "-I", str(first)], survey_dir, timeout=60)
        except Exception:
            continue
        m = re.search(r"Number of Records:\s+(\d+)", r.stdout or "")
        if m and int(m.group(1)) > 0:
            return fmt
    return None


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
    return files, ""


def process_survey(page_url: str, rows: list[dict], cache: dict[str, dict],
                   cache_path: Path, max_files: int, max_mb: int) -> list[dict]:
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
    for row in rows:
        fid = row["feature_id"]
        if fid in cache:
            out.append(cache[fid])
            continue
        lat, lng = float(row["lat"]), float(row["lng"])
        half = 0.30
        base = folder / f"grid_{fid}"
        region = f"{lng - half}/{lng + half}/{lat - half}/{lat + half}"
        res = {
            "feature_id": fid, "survey": name, "platform": row.get("platform", ""),
            "nearest_track_km": row.get("nearest_track_km"), "file_count": row.get("file_count"),
            "format": fmt, "status": "no_data", "error": "",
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
    ap.add_argument("--max-file-count", type=int, default=50)
    ap.add_argument("--max-surveys", type=int, default=20)
    ap.add_argument("--max-files", type=int, default=80)
    ap.add_argument("--max-mb", type=int, default=300)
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
    urls = [u for u in groups if u][: args.max_surveys]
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
                       args.max_files, args.max_mb)

    results = list(cache.values())

    fields = ["feature_id", "survey", "platform", "nearest_track_km", "file_count", "format",
              "status", "base_m", "summit_m", "relief_m", "relief_ratio", "peak_offset_km",
              "valid_fraction", "error"]
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    confirmed = [r for r in results if r.get("status") == "sonar_confirmed"]
    print(f"wrote {args.out}: {len(results)} candidates, {len(confirmed)} confirmed", flush=True)


if __name__ == "__main__":
    main()
