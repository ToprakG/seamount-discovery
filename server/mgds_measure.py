"""Download MGDS MBSystem files and measure them against the candidate.

MGDS requires a small POST form (terms acceptance) to return a tar:
  https://api.marine-geo.org/services/download/download_accept.php
with client=DataLink, force_download=1, data_uids=<uid>, purpose=Research.

For each of the nearest candidates in `mgds_coverage.csv`, download the nearest
MGDS file, decompress, grid a +/-0.30 degree window with MB-System, and measure
relief/offset. Results compare the independent MGDS survey with the NCEI patch
that put the candidate in the review packet.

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


def download(uid: str, dest: Path) -> Path:
    data = urllib.parse.urlencode({
        "client": "DataLink", "force_download": "1",
        "data_uids": uid, "purpose": "Research",
    }).encode()
    req = urllib.request.Request(POST, data=data, headers=UA)
    dest.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = r.read()
    tar_path = dest / f"{uid}.tar"
    tar_path.write_bytes(raw)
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
             if p.is_file() and (".mb" in p.suffix or p.suffix.startswith(".mb"))]
    if not files:
        files = [p for p in sorted(folder.iterdir())
                 if p.is_file() and p.suffix not in (".tar", ".gz", ".grd", ".xyz", ".mb-1")]
    if not files:
        return {"status": "no_data", "reason": "no MB file"}
    first = files[0]
    fmt = detect_format(folder, first)
    if fmt is None:
        return {"status": "no_data", "reason": "format not detected"}
    datalist = folder / "mgds.mb-1"
    datalist.write_text("\n".join(f"{p.resolve()} {fmt} 1.0" for p in files) + "\n")
    base = folder / "mgds_grid"
    region = f"{lng - 0.30}/{lng + 0.30}/{lat - 0.30}/{lat + 0.30}"
    g = _run(["mbgrid", "-I", str(datalist.resolve()), "-O", str(base.resolve()),
              "-R", region, "-E", "100", "-A2", "-N"], folder, timeout=900)
    grid = folder / "mgds_grid.grd"
    if g.returncode != 0 or not grid.exists():
        return {"status": "no_data", "reason": "mbgrid failed"}
    xyz = folder / "mgds_grid.xyz"
    with xyz.open("w") as out:
        subprocess.run(["gmt", "grd2xyz", str(grid.resolve()), "-s"],
                       cwd=folder, check=True, stdout=out, stderr=subprocess.DEVNULL)
    m = measure_xyz(xyz, lat, lng, height)
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--half", type=float, default=0.35)
    args = ap.parse_args()

    cov = [r for r in csv.DictReader((CAND / "mgds_coverage.csv").open())
           if r["nearest_uid"] and r["nearest_km"] and float(r["nearest_km"]) <= 5.0]
    cov.sort(key=lambda r: float(r["nearest_km"]))
    files = list(csv.DictReader((CAND / "mgds_files.csv").open()))
    packet = {r["feature_id"]: r for r in csv.DictReader((CAND / "review_packet.csv").open())}
    out_rows = []
    for c in cov[: args.top]:
        fid = c["feature_id"]
        uid = c["nearest_uid"]
        p = packet.get(fid, {})
        lat, lng = float(c["lat"]), float(c["lng"])
        height = float(p.get("height_m") or 450)
        dest = MGDS / f"{fid}_{uid}"
        rec = {
            "feature_id": fid, "data_uid": uid, "entry": c["nearest_entry"],
            "file": c["nearest_file"], "mgds_km": c["nearest_km"],
            "ncei_relief_m": p.get("relief_m"), "ncei_offset_km": p.get("offset_km"),
            "height_m": height, "status": "no_data", "reason": "",
            "relief_m": None, "offset_km": None, "valid_fraction": None,
        }
        try:
            if not any(dest.glob("*.mb*")):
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
        out_rows.append(rec)
        print(f"{fid} {c['nearest_entry']} uid={uid} {rec['status']} "
              f"relief={rec['relief_m']} off={rec['offset_km']} "
              f"(NCEI {rec['ncei_relief_m']} / {rec['ncei_offset_km']})", flush=True)

    fields = list(out_rows[0].keys()) if out_rows else []
    out = CAND / "mgds_measurements.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    summary = {
        "tested": len(out_rows),
        "confirmed": [r["feature_id"] for r in out_rows if r["status"] == "sonar_confirmed"],
        "rows": out_rows,
    }
    (CAND / "mgds_measurements.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"tested": len(out_rows), "confirmed": summary["confirmed"]}, indent=2))


if __name__ == "__main__":
    main()
