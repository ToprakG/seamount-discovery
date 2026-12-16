"""Download MGDS MBSystem files and measure them against the candidate.

MGDS requires a small POST form (terms acceptance) to return a tar:
  https://api.marine-geo.org/services/download/download_accept.php
with client=DataLink, force_download=1, data_uids=<uid>, purpose=Research.

For each passing candidate with an MGDS file within --max-km, try the nearest
few files, grid a +/-0.35 degree window with MB-System, and measure
relief/offset. Each download is deleted after measurement to keep disk flat.

Outputs: data/candidates/mgds_measurements.csv + summary JSON.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import shutil
import subprocess
import tarfile
import urllib.parse
import urllib.request
from pathlib import Path

from .mb_batch import _run, detect_format
from .mb_process import measure_xyz

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "data" / "candidates"
MGDS = ROOT / "data" / "mgds"
MGDS.mkdir(parents=True, exist_ok=True)
POST = "https://api.marine-geo.org/services/download/download_accept.php"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/1.0)"}
OUT = CAND / "mgds_measurements.csv"
SUMMARY = CAND / "mgds_measurements.json"


def download(uid: str, dest: Path) -> Path:
    data = urllib.parse.urlencode({
        "client": "DataLink", "force_download": "1",
        "data_uids": uid, "purpose": "Research",
    }).encode()
    req = urllib.request.Request(POST, data=data, headers=UA)
    dest.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = r.read()
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for member in tf.getmembers():
            if member.isfile():
                name = Path(member.name).name
                out = dest / name
                with tf.extractfile(member) as src, out.open("wb") as fh:
                    shutil.copyfileobj(src, fh)
                if out.suffix == ".gz":
                    plain = out.with_suffix("")
                    with gzip.open(out, "rb") as gz, plain.open("wb") as fh:
                        shutil.copyfileobj(gz, fh)
    return dest


def measure(folder: Path, lat: float, lng: float, height: float) -> dict:
    files = [p for p in sorted(folder.iterdir())
             if p.is_file() and (".mb" in p.suffix or p.suffix.lower() in (".gsf", ".all"))]
    if not files:
        files = [p for p in sorted(folder.iterdir())
                 if p.is_file() and p.suffix.lower() not in
                 (".tar", ".gz", ".grd", ".xyz", ".mb-1", ".txt", ".fbt", ".fnv",
                  ".inf", ".history", ".cmd", ".json")]
    if not files:
        return {"status": "no_data", "reason": "no MB file"}
    first = files[0]
    fmt = detect_format(folder, first)
    if fmt is None:
        return {"status": "no_data", "reason": "format not detected"}
    datalist = folder / "mgds.mb-1"
    datalist.write_text("\n".join(f"{p.resolve()} {fmt} 1.0" for p in files) + "\n")
    base = folder / "mgds_grid"
    region = f"{lng - 0.35}/{lng + 0.35}/{lat - 0.35}/{lat + 0.35}"
    g = _run(["mbgrid", "-I", str(datalist.resolve()), "-O", str(base.resolve()),
              "-R", region, "-E", "100", "-A2", "-N"], folder, timeout=900)
    grid = folder / "mgds_grid.grd"
    if g.returncode != 0 or not grid.exists():
        return {"status": "no_data", "reason": "mbgrid failed"}
    xyz = folder / "mgds_grid.xyz"
    with xyz.open("w") as out:
        subprocess.run(["gmt", "grd2xyz", str(grid.resolve()), "-s"],
                       cwd=folder, check=True, stdout=out, stderr=subprocess.DEVNULL)
    return measure_xyz(xyz, lat, lng, height)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-km", type=float, default=20.0)
    ap.add_argument("--tries", type=int, default=2)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cov = [r for r in csv.DictReader((CAND / "mgds_coverage.csv").open())
           if r["nearest_km"] and float(r["nearest_km"]) <= args.max_km]
    cov.sort(key=lambda r: float(r["nearest_km"]))
    files_by = {}
    for r in csv.DictReader((CAND / "mgds_files.csv").open()):
        files_by.setdefault(r["feature_id"], []).append(r)
    for v in files_by.values():
        v.sort(key=lambda h: float(h["distance_km"]) if h["distance_km"] else 9e9)
    packet = {r["feature_id"]: r for r in csv.DictReader((CAND / "review_packet.csv").open())}

    existing = {}
    if OUT.exists() and not args.force:
        for r in csv.DictReader(OUT.open()):
            existing[r["feature_id"]] = r
    print(f"{len(cov)} candidates within {args.max_km} km; {len(existing)} already recorded", flush=True)

    rows = []
    for c in cov:
        fid = c["feature_id"]
        if fid in existing and existing[fid].get("status") == "sonar_confirmed":
            rows.append(existing[fid])
            continue
        p = packet.get(fid, {})
        lat, lng = float(c["lat"]), float(c["lng"])
        height = float(p.get("height_m") or 450)
        attempts = files_by.get(fid, [])[: args.tries]
        rec = {
            "feature_id": fid, "data_uid": "", "entry": "", "file": "",
            "mgds_km": c["nearest_km"], "ncei_relief_m": p.get("relief_m"),
            "ncei_offset_km": p.get("offset_km"), "height_m": height,
            "status": "no_data", "reason": "no file", "relief_m": None,
            "offset_km": None, "valid_fraction": None, "attempt": 0,
        }
        for i, f in enumerate(attempts, 1):
            uid = f["data_uid"]
            dest = MGDS / f"{fid}_{uid}"
            rec.update({"data_uid": uid, "entry": f["entry_id"],
                        "file": f["file_name"], "mgds_km": f["distance_km"],
                        "attempt": i, "status": "no_data", "reason": "",
                        "relief_m": None, "offset_km": None, "valid_fraction": None})
            try:
                download(uid, dest)
                m = measure(dest, lat, lng, height)
                rec.update({
                    "status": m.get("status", "no_data"),
                    "relief_m": m.get("relief_m"),
                    "offset_km": m.get("peak_offset_km"),
                    "valid_fraction": m.get("valid_fraction"),
                    "reason": m.get("reason", ""),
                })
            except Exception as exc:
                rec["reason"] = repr(exc)[:140]
            finally:
                shutil.rmtree(dest, ignore_errors=True)
            if rec["status"] != "no_data":
                break
        rows.append(rec)
        print(f"{fid} {rec['entry']} uid={rec['data_uid']} {rec['status']} "
              f"relief={rec['relief_m']} off={rec['offset_km']} "
              f"(NCEI {rec['ncei_relief_m']} / {rec['ncei_offset_km']})", flush=True)
        # write incrementally
        fields = list(rows[0].keys())
        with OUT.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            w.writeheader(); w.writerows(rows)

    fields = list(rows[0].keys()) if rows else []
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    summary = {
        "tested": len(rows),
        "confirmed": [r["feature_id"] for r in rows if r["status"] == "sonar_confirmed"],
        "rejected": [r["feature_id"] for r in rows if r["status"] == "rejected_shape"],
        "no_data": [r["feature_id"] for r in rows if r["status"] == "no_data"],
        "rows": rows,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in summary.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
