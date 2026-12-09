"""Reconcile and verify the entire discovery history.

This is the batch counterpart to the live scanner.  It:

1. reads every `discovery` record from `data/scan_history.jsonl`;
2. deduplicates candidate locations with a geodesic 5 km clustering pass;
3. runs catalog, sonar/TID and optional impact verification on the unique set;
4. writes an authoritative table and a summary;
5. updates `data/seen_cells.json` so a restarted scanner does not re-emit them.

The live scanner remains append-only; this is the "verify everything" pass.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from seamount_pipeline.dedup import haversine_km

from .catalog import SioCatalog
from .catalog_full import FullCatalog
from .impact import ImpactLayers
from .state import DATA_DIR, RESEARCH_DIR, ScanState
from .verification import Verifier

CANDIDATES_DIR = DATA_DIR / "candidates"
CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)


def load_discoveries(path: Path):
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            if '"kind":"discovery"' not in line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            d = item.get("data") or {}
            if "lat" not in d or "lng" not in d:
                continue
            yield d


def deduplicate(records: list[dict], radius_km: float = 5.0) -> list[dict]:
    """Grid-bucketed geodesic clustering; keep the highest-confidence observation."""
    ordered = sorted(
        records,
        key=lambda r: (-float(r.get("confidence") or 0.0), int(r.get("id") or 10**9)),
    )
    kept: list[dict] = []
    buckets: dict[tuple[int, int], list[dict]] = {}
    cell_deg = 0.1  # ~11 km; 3x3 neighbourhood covers a 5 km radius

    def bkey(lat: float, lng: float) -> tuple[int, int]:
        return int(math.floor(lat / cell_deg)), int(math.floor(lng / cell_deg))

    for r in ordered:
        lat, lng = float(r["lat"]), float(r["lng"])
        bi, bj = bkey(lat, lng)
        match = None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for k in buckets.get((bi + di, bj + dj), ()):
                    d = haversine_km(lat, lng, float(k["lat"]), float(k["lng"]))
                    if d <= radius_km:
                        match = k
                        break
                if match:
                    break
            if match:
                break
        if match is None:
            r = dict(r)
            r["n_observations"] = 1
            r["source_ids"] = [r.get("id")]
            kept.append(r)
            buckets.setdefault((bi, bj), []).append(r)
        else:
            match["n_observations"] = int(match.get("n_observations", 1)) + 1
            match.setdefault("source_ids", []).append(r.get("id"))
            if float(r.get("confidence") or 0.0) > float(match.get("confidence") or 0.0):
                match["confidence"] = r.get("confidence")
    return kept


def _fresh(row: dict) -> bool:
    """True when an existing row already carries the current verification stack."""
    v = row.get("verification") or {}
    layers = v.get("layers") or {}
    tid = layers.get("tid") or {}
    return bool(
        v.get("status") not in (None, "pending")
        and v.get("radius_km") is not None
        and layers.get("dcdb") is not None
        and tid.get("points") == 5
    )


class ExistingIndex:
    """5 km lookup over an existing reconciled table for --resume."""

    def __init__(self, rows: list[dict], cell_deg: float = 0.1):
        self.cell = cell_deg
        self.rows = rows
        self.used: set[int] = set()
        self.buckets: dict[tuple[int, int], list[dict]] = {}
        for r in rows:
            try:
                lat, lng = float(r["lat"]), float(r["lng"])
            except (KeyError, TypeError, ValueError):
                continue
            self.buckets.setdefault(self._key(lat, lng), []).append(r)

    def _key(self, lat: float, lng: float) -> tuple[int, int]:
        return int(math.floor(lat / self.cell)), int(math.floor(lng / self.cell))

    def nearest(self, lat: float, lng: float, radius_km: float) -> dict | None:
        bi, bj = self._key(lat, lng)
        best = None
        best_d = radius_km
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for r in self.buckets.get((bi + di, bj + dj), ()):
                    if id(r) in self.used:
                        continue
                    d = haversine_km(lat, lng, float(r["lat"]), float(r["lng"]))
                    if d <= best_d:
                        best_d = d
                        best = r
        if best is not None:
            self.used.add(id(best))
        return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", default=str(DATA_DIR / "scan_history.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--radius-km", type=float, default=5.0)
    ap.add_argument("--skip-verification", action="store_true")
    ap.add_argument("--skip-tid", action="store_true", help="skip the flaky NCEI TID identify")
    ap.add_argument("--skip-dcdb", action="store_true", help="skip the remote IHO DCDB trackline layer")
    ap.add_argument("--skip-csb", action="store_true", help="skip the IHO crowdsourced bathymetry layer")
    ap.add_argument("--impact", action="store_true", help="also query cables/MPA (slower)")
    ap.add_argument("--update-seen", action="store_true", help="merge into data/seen_cells.json")
    ap.add_argument("--resume", action="store_true", help="reuse rows already verified by the current stack")
    ap.add_argument("--workers", type=int, default=4, help="parallel verification workers")
    ap.add_argument("--out", default=str(CANDIDATES_DIR / "reconciled.jsonl"))
    args = ap.parse_args()

    records = list(load_discoveries(Path(args.history)))
    if args.limit:
        records = records[: args.limit]
    print(f"loaded {len(records):,} discovery records")

    unique = deduplicate(records, radius_km=args.radius_km)
    print(f"deduplicated to {len(unique):,} unique candidates at {args.radius_km} km")

    catalog = FullCatalog()
    verifier = None if args.skip_verification else Verifier(
        use_tid=not args.skip_tid, local_sonar=True, use_dcdb=not args.skip_dcdb,
        use_csb=not args.skip_csb
    )
    impact = ImpactLayers() if args.impact else None
    out_path = Path(args.out)

    existing: list[dict] = []
    if args.resume and out_path.exists():
        with out_path.open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    existing.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    index = ExistingIndex(existing)
    print(f"resume index: {len(existing):,} existing rows", flush=True)

    # Prepare rows: reuse fresh rows, resolve catalog matches, queue the rest.
    prepared: list[tuple[str, dict, object]] = []
    verify_slots: list[int] = []
    resumed = 0
    matched = 0
    for r in unique:
        lat, lng = float(r["lat"]), float(r["lng"])
        r["feature_id"] = ScanState.feature_id(lat, lng)
        old = index.nearest(lat, lng, args.radius_km) if index.rows else None
        if old is not None and _fresh(old):
            row = dict(old)
            row["feature_id"] = r["feature_id"]
            row["n_observations"] = r.get("n_observations", 1)
            row["source_ids"] = r.get("source_ids", [])
            row["resumed"] = True
            prepared.append(("resumed", row, None))
            resumed += 1
            continue
        match = catalog.match(lng, lat, float(r.get("height") or 0.0), 6.0)
        if match is not None:
            prepared.append(("catalog", r, match))
            matched += 1
        else:
            prepared.append(("verify", r, None))
            verify_slots.append(len(prepared) - 1)

    results: dict[int, tuple] = {}
    if verifier is not None and verify_slots:
        print(f"verifying {len(verify_slots):,} candidates with {args.workers} workers", flush=True)

        def work(row: dict):
            lat, lng = float(row["lat"]), float(row["lng"])
            v = verifier.verify(lat, lng, 6.0)
            ctx = impact.context(lat, lng) if impact is not None else None
            return v, ctx

        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            for i, (v, ctx) in zip(verify_slots, pool.map(work, [prepared[i][1] for i in verify_slots])):
                results[i] = (v, ctx)

    counts: Counter = Counter()
    with out_path.open("w", encoding="utf-8") as fh:
        for i, (tag, r, match) in enumerate(prepared, 1):
            lat, lng = float(r["lat"]), float(r["lng"])
            if tag == "resumed":
                status = r.get("status") or "novel_candidate"
            elif tag == "catalog":
                status = "known_catalog"
                r["catalog_match"] = {
                    "name": match.name,
                    "distance_km": match.distance_km,
                    "height_m": match.height_m,
                }
                if impact is not None:
                    r["impact_context"] = impact.context(lat, lng)
            elif verifier is None:
                status = "unverified"
            else:
                v, ctx = results[i - 1]
                status = {
                    "direct_tid": "direct_tid",
                    "sonar_covered": "sonar_covered",
                    "no_public_sonar": "novel_candidate",
                    "pending": "pending",
                    "partial": "review",
                }.get(v.status, v.status)
                r["verification"] = v.as_dict()
                if ctx is not None:
                    r["impact_context"] = ctx
            r["status"] = status
            counts[status] += 1
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
            if i % 100 == 0:
                print(f"  {i}/{len(prepared)} · {dict(counts)}", flush=True)

    state = ScanState()
    state.load_seen()
    if args.update_seen:
        for r in prepared:
            state.seen_cells.add(state.cell_key(float(r[1]["lat"]), float(r[1]["lng"])))
        (DATA_DIR / "seen_cells.json").write_text(
            json.dumps(sorted(state.seen_cells)), encoding="utf-8"
        )

    summary = {
        "history_records": len(records),
        "unique_candidates": len(unique),
        "radius_km": args.radius_km,
        "resumed": resumed,
        "known_catalog": matched,
        "verified": len(verify_slots),
        "status_counts": dict(counts),
        "output": str(out_path),
        "seen_cells": len(state.seen_cells) if args.update_seen else None,
    }
    (RESEARCH_DIR / "reconcile_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
