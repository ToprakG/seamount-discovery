"""Seamount discovery pipeline: one state machine, cohort runner, live state.

This is the orchestration layer over the existing detectors and verifiers.  It
does not add new science; it makes the evidence resumable, atomic and
publishable, in the shape of a live cohort search.

    python -m server.pipeline init
    python -m server.pipeline import
    python -m server.pipeline run --cohort 200 --workers 8
    python -m server.pipeline publish
    python -m server.pipeline status
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sqlite3
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import tifffile

from .crossmatch import load_sdust
from .sonar_confirm import evaluate as sonar_evaluate, measure
from .state import DATA_DIR, RESEARCH_DIR
from .verification import NceiTid

DB = DATA_DIR / "pipeline.sqlite3"
CAND = DATA_DIR / "candidates"
LIVE = DATA_DIR / "live.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.3)"}

DEM = "https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/DEM_global_mosaic/ImageServer/exportImage"
MAG = "https://gis.ngdc.noaa.gov/arcgis/rest/services/EMAG2v3/ImageServer/exportImage"


# --------------------------------------------------------------------------- #
# DB
# --------------------------------------------------------------------------- #
def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS candidates (
            feature_id TEXT PRIMARY KEY,
            lat REAL, lng REAL, height REAL, vgg REAL, confidence REAL,
            catalog_km REAL, catalog_name TEXT,
            status TEXT DEFAULT 'new',
            tier TEXT,
            score REAL DEFAULT 0,
            processed INTEGER DEFAULT 0,
            reason TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS evidence (
            feature_id TEXT, stage TEXT, payload TEXT, source TEXT,
            version TEXT, fetched_at TEXT,
            PRIMARY KEY (feature_id, stage, version)
        );
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, cohort INTEGER, started TEXT, finished TEXT,
            counts TEXT
        );
        """
    )
    return con


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def put_evidence(con, fid: str, stage: str, payload: dict, source: str,
                 version: str = "v1") -> None:
    con.execute(
        "INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?,?)",
        (fid, stage, json.dumps(payload, separators=(",", ":")), source, version, now()),
    )


def get_evidence(con, fid: str, stage: str) -> dict | None:
    row = con.execute(
        "SELECT payload FROM evidence WHERE feature_id=? AND stage=? ORDER BY fetched_at DESC LIMIT 1",
        (fid, stage),
    ).fetchone()
    return json.loads(row["payload"]) if row else None


# --------------------------------------------------------------------------- #
# Import existing artifacts
# --------------------------------------------------------------------------- #
def import_artifacts(con) -> dict:
    cross = CAND / "crossmatched.jsonl"
    if not cross.exists():
        raise SystemExit(f"missing {cross}; run server.crossmatch first")

    # sonar_check by feature
    sonar = {}
    for name in ("sonar_confirmed.jsonl", "raw_archive_measured.jsonl"):
        p = CAND / name
        if not p.exists():
            continue
        for line in p.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("sonar_check"):
                sonar[r.get("feature_id")] = r["sonar_check"]

    # shape review
    shape = {}
    p = CAND / "sonar_review.jsonl"
    if p.exists():
        for line in p.open(encoding="utf-8", errors="ignore"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            shape[r.get("feature_id")] = r

    # non-sonar evidence for the 14
    import csv
    nonsonar = {}
    p = CAND / "nonsonar_evidence.csv"
    if p.exists():
        for r in csv.DictReader(p.open(encoding="utf-8")):
            nonsonar[r["feature_id"]] = r

    n = 0
    for line in cross.open(encoding="utf-8", errors="ignore"):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        fid = r.get("feature_id")
        if not fid:
            continue
        match = r.get("sdust_match") or {}
        con.execute(
            "INSERT OR REPLACE INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, float(r["lat"]), float(r["lng"]), float(r.get("height") or 0),
             float(r.get("vgg") or 0), float(r.get("confidence") or 0),
             match.get("distance_km"), match.get("name") or "",
             r.get("new_status") or "new", None, 0, 0, None, now()),
        )
        if r.get("verification"):
            put_evidence(con, fid, "tid", r["verification"], "ncei_identify")
        if r.get("sdust_match"):
            put_evidence(con, fid, "catalog", r["sdust_match"], "sdust")
        if fid in sonar:
            put_evidence(con, fid, "sonar", sonar[fid], "ncei_gmrt")
        if fid in shape:
            put_evidence(con, fid, "shape", shape[fid], "sonar_review")
        if fid in nonsonar:
            ns = nonsonar[fid]
            put_evidence(con, fid, "dem", {"relief_m": float(ns["dem_relief_m"]) if ns.get("dem_relief_m") else None,
                                           "source": "dem_global_mosaic"}, "dem")
            put_evidence(con, fid, "mag", {"ptp_nt": float(ns["mag_ptp_nt"]) if ns.get("mag_ptp_nt") else None,
                                           "abs_nt": float(ns["mag_abs_nt"]) if ns.get("mag_abs_nt") else None}, "emag2v3")
        n += 1
    con.commit()
    print(f"imported {n:,} candidates")
    return {"imported": n}


# --------------------------------------------------------------------------- #
# External evidence
# --------------------------------------------------------------------------- #
def _patch(url: str, lat: float, lng: float, half: float = 0.3, size: int = 300):
    p = {
        "bbox": f"{lng - half},{lat - half},{lng + half},{lat + half}",
        "bboxSR": "4326", "imageSR": "4326", "size": f"{size},{size}",
        "format": "tiff", "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation", "f": "image",
    }
    u = url + "?" + urllib.parse.urlencode(p)
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(u, headers=UA)
            with urllib.request.urlopen(req, timeout=45) as resp:
                return tifffile.imread(io.BytesIO(resp.read()))
        except Exception as exc:
            last = exc
            time.sleep(0.6 * (attempt + 1))
    raise last


def stage_dem(row: dict) -> dict:
    try:
        arr = _patch(DEM, row["lat"], row["lng"])
        m = measure(arr, row["lat"], row["lng"], 0.3)
        if not m.get("ok"):
            return {"ok": False, "reason": "no_dem"}
        return {"ok": True, "relief_m": m.get("relief_m"), "base_m": m.get("base_m"),
                "summit_m": m.get("summit_m"), "valid_fraction": m.get("valid_fraction"),
                "source": "dem_global_mosaic"}
    except Exception as exc:
        return {"ok": False, "reason": repr(exc)[:100]}


def stage_mag(row: dict) -> dict:
    try:
        arr = _patch(MAG, row["lat"], row["lng"])
        v = arr[np.isfinite(arr)]
        if v.size == 0:
            return {"ok": False, "reason": "no_mag"}
        return {"ok": True, "min_nt": round(float(v.min()), 1),
                "max_nt": round(float(v.max()), 1),
                "ptp_nt": round(float(v.max() - v.min()), 1),
                "abs_nt": round(float(np.max(np.abs(v))), 1),
                "source": "emag2v3"}
    except Exception as exc:
        return {"ok": False, "reason": repr(exc)[:100]}


def stage_tid(row: dict) -> dict:
    try:
        tid = NceiTid()
        direct, indirect = tid.fractions(row["lat"], row["lng"], 10.0)
        return {"ok": direct is not None, "tid_direct_fraction": direct,
                "tid_indirect_fraction": indirect, "source": "ncei_identify"}
    except Exception as exc:
        return {"ok": False, "reason": repr(exc)[:100]}


# --------------------------------------------------------------------------- #
# Tier
# --------------------------------------------------------------------------- #
def tier_for(cat_km, tid, dem, mag, sonar, shape) -> tuple[str, float, str]:
    if cat_km is not None and cat_km <= 10.0:
        return "catalog", 0.0, "catalog_match"
    tid = float(tid or 0.0)
    dem = float(dem or 0.0)
    mag = float(mag or 0.0)
    sonar = sonar if isinstance(sonar, dict) else {}
    sonar_relief = float(sonar.get("relief_m") or 0.0)
    sonar_offset = sonar.get("peak_offset_deg")
    sonar_valid = float(sonar.get("valid_fraction") or 0.0)
    offset = float((shape or {}).get("peak_offset_deg") or sonar_offset or 9.0)
    aspect = float((shape or {}).get("aspect") or 0.0)
    score = min(1, tid) * 0.25 + min(1, dem / 1000) * 0.25 + min(1, mag / 200) * 0.2 + min(1, sonar_relief / 1000) * 0.3
    if (tid >= 0.5 and dem >= 300 and mag >= 50 and sonar_relief >= 300
            and sonar_offset is not None and sonar_offset <= 0.06 and sonar_valid >= 0.2
            and shape and offset <= 0.06 and aspect <= 1.8 and (cat_km or 0) >= 20):
        return "A", round(score, 3), "multi_evidence"
    signals = sum([tid >= 0.2, dem >= 300, mag >= 40, sonar_relief >= 300])
    if signals >= 2 and (cat_km or 0) >= 20:
        return "B", round(score, 3), f"{signals}_signals"
    return "C", round(score, 3), "gravity_or_weak"


# --------------------------------------------------------------------------- #
# Cohort runner
# --------------------------------------------------------------------------- #
def run_cohort(con, cohort: int, workers: int) -> dict:
    rows = con.execute(
        "SELECT * FROM candidates WHERE processed=0 ORDER BY tier IS NOT NULL, feature_id LIMIT ?",
        (cohort,),
    ).fetchall()
    if not rows:
        print("no unprocessed candidates")
        return {"cohort": 0}

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    started = now()
    catalog_rows = [r for r in rows if r["catalog_km"] is not None and r["catalog_km"] <= 10]
    work_rows = [r for r in rows if not (r["catalog_km"] is not None and r["catalog_km"] <= 10)]
    if catalog_rows:
        con.executemany(
            "UPDATE candidates SET tier='catalog', score=0, processed=1, status='catalog', "
            "reason='catalog_match', updated_at=? WHERE feature_id=?",
            [(now(), r["feature_id"]) for r in catalog_rows],
        )
        con.commit()
    print(f"run {run_id}: {len(rows)} candidates ({len(catalog_rows)} catalog, {len(work_rows)} evidence), {workers} workers", flush=True)

    def work(row):
        d = dict(row)
        fid = d["feature_id"]
        if d.get("catalog_km") is not None and d["catalog_km"] <= 10:
            # Catalog-known: no external calls needed.
            return d, None, None, None, None, None
        # A read-only connection per worker: sqlite3 connections are not shared
        # across threads by default.
        c = sqlite3.connect(DB)
        c.row_factory = sqlite3.Row
        tid = get_evidence(c, fid, "tid") or {}
        dem = get_evidence(c, fid, "dem")
        mag = get_evidence(c, fid, "mag")
        sonar = get_evidence(c, fid, "sonar") or {}
        shape = get_evidence(c, fid, "shape") or {}
        c.close()
        if dem is None:
            dem = stage_dem(d)
        if mag is None:
            mag = stage_mag(d)
        if not tid or tid.get("tid_direct_fraction") is None:
            tid = stage_tid(d)
        return d, tid, dem, mag, sonar, shape

    counts = Counter()
    counts["catalog"] += len(catalog_rows)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, (d, tid, dem, mag, sonar, shape) in enumerate(pool.map(work, [dict(r) for r in work_rows]), 1):
            fid = d["feature_id"]
            if dem is not None:
                put_evidence(con, fid, "dem", dem, "dem_global_mosaic")
            if mag is not None:
                put_evidence(con, fid, "mag", mag, "emag2v3")
            if tid:
                put_evidence(con, fid, "tid", tid, "ncei_identify")
            tier, score, reason = tier_for(
                d.get("catalog_km"),
                (tid or {}).get("tid_direct_fraction"),
                (dem or {}).get("relief_m"),
                (mag or {}).get("ptp_nt"),
                sonar,
                shape,
            )
            con.execute(
                "UPDATE candidates SET tier=?, score=?, processed=1, status=?, reason=?, updated_at=? WHERE feature_id=?",
                (tier, score, "processed", reason, now(), fid),
            )
            counts[tier] += 1
            if i % 25 == 0:
                print(f"  {i}/{len(work_rows)} · {dict(counts)} · {time.time() - t0:.0f}s", flush=True)
    con.execute(
        "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
        (run_id, len(rows), started, now(), json.dumps(dict(counts))),
    )
    con.commit()
    print(f"run {run_id} done: {dict(counts)}", flush=True)
    publish(con)
    return {"run_id": run_id, "cohort": len(rows), "counts": dict(counts)}


def retier_one(con, fid: str) -> str:
    r = con.execute("SELECT * FROM candidates WHERE feature_id=?", (fid,)).fetchone()
    if r is None:
        return "missing"
    tid = get_evidence(con, fid, "tid") or {}
    dem = get_evidence(con, fid, "dem") or {}
    mag = get_evidence(con, fid, "mag") or {}
    sonar = get_evidence(con, fid, "sonar") or {}
    shape = get_evidence(con, fid, "shape") or {}
    tier, score, reason = tier_for(
        r["catalog_km"], tid.get("tid_direct_fraction"), dem.get("relief_m"),
        mag.get("ptp_nt"), sonar, shape)
    con.execute("UPDATE candidates SET tier=?, score=?, reason=?, updated_at=? WHERE feature_id=?",
                (tier, score, reason, now(), fid))
    return tier


def sonar_pass(con, limit: int, workers: int) -> dict:
    rows = con.execute(
        """SELECT c.* FROM candidates c
           WHERE c.tier IN ('A','B')
             AND NOT EXISTS (SELECT 1 FROM evidence e WHERE e.feature_id=c.feature_id AND e.stage='sonar')
           ORDER BY c.score DESC LIMIT ?""", (limit,)
    ).fetchall()
    print(f"sonar pass: {len(rows)} candidates", flush=True)

    def work(row):
        rec = {"lat": row["lat"], "lng": row["lng"], "height": row["height"],
               "verification": {"ncei_coverage_fraction": 1.0}}
        try:
            return row["feature_id"], sonar_evaluate(rec)
        except Exception as exc:
            return row["feature_id"], {"sonar_status": "error", "error": repr(exc)[:100]}

    counts = Counter()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, (fid, res) in enumerate(pool.map(work, rows), 1):
            put_evidence(con, fid, "sonar", res, "ncei_gmrt")
            tier = retier_one(con, fid)
            counts[res.get("sonar_status", "unknown")] += 1
            counts[f"tier_{tier}"] += 1
            if i % 25 == 0:
                con.commit()
                print(f"  {i}/{len(rows)} · {dict(counts)}", flush=True)
    con.commit()
    publish(con)
    print(f"sonar pass done: {dict(counts)}")
    return dict(counts)


def retier(con) -> dict:
    con.execute("UPDATE candidates SET tier=NULL, score=0, reason=NULL")
    rows = con.execute("SELECT * FROM candidates").fetchall()
    counts = Counter()
    for r in rows:
        fid = r["feature_id"]
        tid = get_evidence(con, fid, "tid") or {}
        dem = get_evidence(con, fid, "dem") or {}
        mag = get_evidence(con, fid, "mag") or {}
        sonar = get_evidence(con, fid, "sonar") or {}
        shape = get_evidence(con, fid, "shape") or {}
        tier, score, reason = tier_for(
            r["catalog_km"], tid.get("tid_direct_fraction"), dem.get("relief_m"),
            mag.get("ptp_nt"), sonar, shape)
        if not r["processed"] and tier != "catalog":
            continue
        if not r["processed"] and tier == "catalog":
            tier, score, reason = "catalog", 0.0, "catalog_match"
        con.execute("UPDATE candidates SET tier=?, score=?, reason=?, updated_at=? WHERE feature_id=?",
                    (tier, score, reason, now(), fid))
        counts[tier] += 1
    con.commit()
    publish(con)
    print(f"retiered: {dict(counts)}")
    return dict(counts)


# --------------------------------------------------------------------------- #
# Publish live.json
# --------------------------------------------------------------------------- #
def _csv_count(path) -> int:
    try:
        with open(path, encoding="utf-8") as fh:
            return max(0, sum(1 for _ in fh) - 1)
    except OSError:
        return 0


def publish(con) -> dict:
    total = con.execute("SELECT COUNT(*) c FROM candidates").fetchone()["c"]
    processed = con.execute("SELECT COUNT(*) c FROM candidates WHERE processed=1").fetchone()["c"]
    tiers = {r["tier"]: r["c"] for r in con.execute(
        "SELECT tier, COUNT(*) c FROM candidates WHERE tier IS NOT NULL GROUP BY tier")}
    sonar_checked = con.execute(
        "SELECT COUNT(DISTINCT feature_id) c FROM evidence WHERE stage='sonar'").fetchone()["c"]
    catalog_known = con.execute(
        "SELECT COUNT(*) c FROM candidates WHERE status LIKE 'catalog%' OR tier='catalog'").fetchone()["c"]
    recent = []
    for r in con.execute(
        "SELECT * FROM candidates WHERE tier IN ('A','B') ORDER BY score DESC LIMIT 20"
    ):
        recent.append({
            "feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
            "height_m": r["height"], "confidence": r["confidence"],
            "tier": r["tier"], "score": r["score"],
            "catalog_km": r["catalog_km"], "reason": r["reason"],
        })
    runs = [dict(r) for r in con.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 50")]
    live = {
        "generated_utc": now(),
        "summary": {
            "candidates": total,
            "processed": processed,
            "catalog_known": catalog_known,
            "sonar_checked": sonar_checked,
            "tier_a": tiers.get("A", 0),
            "tier_b": tiers.get("B", 0),
            "tier_c": tiers.get("C", 0),
            "runs": len(runs),
            "final_survivors": _csv_count(CAND / "final_15.csv"),
            "direct_multibeam_survivors": _csv_count(CAND / "final_survivors.csv"),
        },
        "tiers": {"A": tiers.get("A", 0), "B": tiers.get("B", 0), "C": tiers.get("C", 0)},
        "recent": recent,
        "runs": runs,
        "denominators": {"catalog": 69770, "sonar_footprints": 3885},
    }
    tmp = LIVE.with_suffix(".tmp")
    tmp.write_text(json.dumps(live, indent=2), encoding="utf-8")
    tmp.replace(LIVE)
    print(f"published {LIVE}", flush=True)
    return live


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("import")
    sub.add_parser("publish")
    sub.add_parser("status")
    sub.add_parser("retier")
    sp = sub.add_parser("sonar")
    sp.add_argument("--limit", type=int, default=500)
    sp.add_argument("--workers", type=int, default=6)
    r = sub.add_parser("run")
    r.add_argument("--cohort", type=int, default=200)
    r.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    con = connect()
    if args.cmd == "init":
        print(f"initialized {DB}")
    elif args.cmd == "import":
        import_artifacts(con)
        publish(con)
    elif args.cmd == "run":
        run_cohort(con, args.cohort, args.workers)
    elif args.cmd == "publish":
        publish(con)
    elif args.cmd == "retier":
        retier(con)
    elif args.cmd == "sonar":
        sonar_pass(con, args.limit, args.workers)
    elif args.cmd == "status":
        live = publish(con)
        print(json.dumps(live["summary"], indent=2))


if __name__ == "__main__":
    main()
