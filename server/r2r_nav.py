"""Per-file navigation from R2R r2rnav_geocsv products.

The targeted-pull queue needs a position for each raw multibeam file. R2R
publishes a processed navigation product (`r2rnav_geocsv`) per cruise as a tar
of GeoCSV files with time, latitude, and longitude. This module:

  1. downloads the product for a cruise (cached under data/r2r_nav/),
  2. parses the GeoCSV members,
  3. interpolates a position for each raw file's start timestamp,
  4. ranks the files by distance to a candidate.

The NCEI archive behind the R2R redirect returned HTTP 503 on 2026-12-16; the
manifest (`targeted_nav_manifest.csv`) records the 58 cruises that have a
product, and this script can be run as soon as the archive is reachable.

Usage:
  PYTHONPATH=src .venv/bin/python -m server.r2r_nav --cruise FK140307 \
      --candidate-lat 18.0 --candidate-lng -160.0
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import re
import tarfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAV = ROOT / "data" / "r2r_nav"
NAV.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.8)"}


def fetch_nav(cruise: str, fileset: str) -> Path:
    dest = NAV / f"{cruise}_{fileset}.tar"
    if dest.exists() and dest.stat().st_size > 10000:
        return dest
    url = f"https://service.rvdata.us/data/cruise/{cruise}/fileset/{fileset}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r:
            data = r.read()
    except Exception as exc:
        raise RuntimeError(f"download failed for {cruise} fileset {fileset}: {exc}") from exc
    if len(data) < 10000 or data[:2] == b"<!":  # HTML error page
        raise RuntimeError(f"download returned {len(data)} bytes (archive unavailable)")
    dest.write_bytes(data)
    return dest


def _parse_time(s: str) -> float | None:
    s = s.strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%Y%m%dT%H%M%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def parse_nav(tar_path: Path) -> list[tuple[float, float, float]]:
    """Return sorted (epoch_seconds, lat, lon) from all GeoCSV members."""
    pts: list[tuple[float, float, float]] = []
    with tarfile.open(tar_path) as tf:
        for member in tf.getmembers():
            if not member.isfile() or member.size > 200_000_000:
                continue
            if not re.search(r"\.(csv|txt)$", member.name, re.I):
                continue
            raw = tf.extractfile(member)
            if raw is None:
                continue
            text = io.TextIOWrapper(raw, encoding="utf-8", errors="ignore")
            header = None
            for line in text:
                if line.startswith("#"):
                    continue
                if header is None:
                    header = [c.strip().lower() for c in line.split(",")]
                    continue
                if not line.strip():
                    continue
                vals = line.rstrip("\n").split(",")
                if len(vals) < len(header):
                    continue
                rec = dict(zip(header, vals))
                tkey = next((k for k in rec if "time" in k or k in ("date", "utc")), None)
                latkey = next((k for k in rec if "lat" in k), None)
                lonkey = next((k for k in rec if "lon" in k), None)
                if not (tkey and latkey and lonkey):
                    continue
                t = _parse_time(rec[tkey])
                if t is None:
                    continue
                try:
                    pts.append((t, float(rec[latkey]), float(rec[lonkey])))
                except ValueError:
                    continue
    pts.sort()
    return pts


def nearest_position(pts: list[tuple[float, float, float]], t: float) -> tuple[float, float] | None:
    if not pts:
        return None
    import bisect
    ts = [p[0] for p in pts]
    i = bisect.bisect_left(ts, t)
    if i <= 0:
        return pts[0][1], pts[0][2]
    if i >= len(pts):
        return pts[-1][1], pts[-1][2]
    t0, la0, lo0 = pts[i - 1]
    t1, la1, lo1 = pts[i]
    f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
    return la0 + f * (la1 - la0), lo0 + f * (lo1 - lo0)


def hav(a, b, c, d):
    r = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def file_times(links: list[str]) -> list[tuple[str, float]]:
    out = []
    for u in links:
        m = re.search(r"(20\d{6})[_]?(\d{6})", u.rsplit("/", 1)[-1])
        if not m:
            continue
        try:
            t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(
                tzinfo=timezone.utc).timestamp()
            out.append((u, t))
        except ValueError:
            continue
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cruise", required=True)
    ap.add_argument("--fileset", default="")
    ap.add_argument("--candidate-lat", type=float)
    ap.add_argument("--candidate-lng", type=float)
    ap.add_argument("--links-json", default="", help="optional JSON list of raw file URLs")
    args = ap.parse_args()

    fileset = args.fileset
    if not fileset:
        rows = [r for r in csv.DictReader((ROOT / "data" / "candidates" / "targeted_nav_manifest.csv").open())
                if r["cruise"] == args.cruise and r["has_nav"] == "True"]
        if not rows:
            raise SystemExit(f"no nav fileset in manifest for {args.cruise}")
        fileset = rows[0]["nav_fileset"]
    tar_path = fetch_nav(args.cruise, fileset)
    pts = parse_nav(tar_path)
    print(f"{args.cruise}: {len(pts)} nav points, {pts[0][0] if pts else 0}..{pts[-1][0] if pts else 0}")

    if args.links_json:
        import json
        links = json.loads(Path(args.links_json).read_text())
        rows = []
        for u, t in file_times(links):
            pos = nearest_position(pts, t)
            if pos is None:
                continue
            lat, lng = pos
            dist = None
            if args.candidate_lat is not None and args.candidate_lng is not None:
                dist = round(hav(args.candidate_lat, args.candidate_lng, lat, lng), 1)
            rows.append({"file": u.rsplit("/", 1)[-1], "epoch": int(t),
                         "lat": round(lat, 5), "lng": round(lng, 5), "distance_km": dist})
        rows.sort(key=lambda r: (r["distance_km"] if r["distance_km"] is not None else 9e9))
        out = ROOT / "data" / "candidates" / f"file_nav_{args.cruise}.csv"
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["file", "epoch", "lat", "lng", "distance_km"])
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {out}: {len(rows)} files; nearest {rows[0] if rows else None}")


if __name__ == "__main__":
    main()
