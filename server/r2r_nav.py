"""Per-file navigation from R2R r2rnav_geocsv products.

R2R publishes a processed navigation product (`r2rnav_geocsv`) per cruise.
The download redirects to an NCEI archive directory containing GeoCSV files
(one-minute and best-resolution tracks). A cookie jar is required to follow the
NCEI archive redirects.

This module:
  1. resolves the R2R fileset to the NCEI directory and downloads the GeoCSV,
  2. parses time, latitude, longitude,
  3. interpolates a position for each raw multibeam file timestamp,
  4. ranks the files by distance to a candidate.

Usage:
  PYTHONPATH=src .venv/bin/python -m server.r2r_nav --cruise KN204-02 \
      --fileset 603627 --candidate-lat 31.27811 --candidate-lng -54.95438 \
      --links-json links.json
"""

from __future__ import annotations

import argparse
import csv
import http.cookiejar
import io
import json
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


def _opener():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def fetch_nav(cruise: str, fileset: str) -> Path:
    dest = NAV / cruise
    dest.mkdir(parents=True, exist_ok=True)
    have = list(dest.glob("*.geoCSV")) + list(dest.glob("*.csv"))
    if have:
        return dest
    url = f"https://service.rvdata.us/data/cruise/{cruise}/fileset/{fileset}"
    op = _opener()
    try:
        with op.open(urllib.request.Request(url, headers=UA), timeout=600) as r:
            data = r.read()
            ctype = r.headers.get("Content-Type", "")
            final = r.geturl()
    except Exception as exc:
        raise RuntimeError(f"download failed for {cruise} fileset {fileset}: {exc}") from exc

    if "tar" in ctype or data[:2] != b"<!":
        tar_path = NAV / f"{cruise}_{fileset}.tar"
        tar_path.write_bytes(data)
        try:
            with tarfile.open(tar_path) as tf:
                tf.extractall(dest)
            return dest
        except Exception:
            return tar_path

    # directory listing -> data/ -> GeoCSV files
    html = data.decode("utf-8", "ignore")
    links = [l for l in re.findall(r'href="([^"]+)"', html) if not l.startswith("?")]
    data_dirs = [l for l in links if l.rstrip("/").endswith("data")]
    if data_dirs:
        base = urllib.parse.urljoin(final, data_dirs[0].rstrip("/") + "/")
        with op.open(urllib.request.Request(base, headers=UA), timeout=60) as r:
            listing = r.read().decode("utf-8", "ignore")
        files = [l for l in re.findall(r'href="([^"]+)"', listing)
                 if re.search(r"\.(geoCSV|csv|txt)$", l, re.I)]
        # prefer one-minute track for size, fall back to bestres
        files.sort(key=lambda n: (0 if "1min" in n else 1, n))
        for name in files:
            target = dest / Path(name).name
            if target.exists():
                continue
            with op.open(urllib.request.Request(urllib.parse.urljoin(base, name), headers=UA),
                         timeout=300) as r:
                target.write_bytes(r.read())
        if any(dest.iterdir()):
            return dest
    raise RuntimeError(f"no GeoCSV found at {final}")


def _parse_time(s: str) -> float | None:
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def _parse_member(text: str) -> list[tuple[float, float, float]]:
    pts = []
    header = None
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        if header is None:
            header = [c.strip().lower() for c in line.split(",")]
            continue
        vals = line.split(",")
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
    return pts


def parse_nav(path: Path) -> list[tuple[float, float, float]]:
    pts: list[tuple[float, float, float]] = []
    if path.is_dir():
        for p in sorted(path.glob("*")):
            if p.suffix.lower() in (".geocsv", ".csv", ".txt") and p.is_file():
                try:
                    pts += _parse_member(p.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
    else:
        with tarfile.open(path) as tf:
            for member in tf.getmembers():
                if member.isfile() and re.search(r"\.(geocsv|csv|txt)$", member.name, re.I):
                    raw = tf.extractfile(member)
                    if raw is not None:
                        pts += _parse_member(raw.read().decode("utf-8", errors="ignore"))
    pts.sort()
    return pts


def nearest_position(pts: list[tuple[float, float, float]], t: float):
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
    ap.add_argument("--links-json", default="", help="JSON list of raw file URLs")
    args = ap.parse_args()

    fileset = args.fileset
    if not fileset:
        rows = [r for r in csv.DictReader((ROOT / "data" / "candidates" / "targeted_nav_manifest.csv").open())
                if r["cruise"] == args.cruise and r["has_nav"] == "True"]
        if not rows:
            raise SystemExit(f"no nav fileset in manifest for {args.cruise}")
        fileset = rows[0]["nav_fileset"]
    path = fetch_nav(args.cruise, fileset)
    pts = parse_nav(path)
    print(f"{args.cruise}: {len(pts)} nav points, {pts[0][0] if pts else 0}..{pts[-1][0] if pts else 0}")

    if args.links_json:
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
