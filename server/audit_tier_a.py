"""Shape-audit Tier A: fetch the sonar patch again and measure the edifice.

Adds a `shape` evidence row (aspect, components, radius, offset) and re-tiers.
Tier A now requires a shape audit; a swath edge or elongated ridge cannot stay A.
"""

from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from .pipeline import connect, publish, put_evidence, retier_one
from .sonar_confirm import gmrt_patch, ncei_patch
from .sonar_review import shape_metrics
from .state import DATA_DIR


def main(workers: int = 6, limit: int = 0, include_b: bool = False) -> None:
    con = connect()
    where = "tier='A'"
    if include_b:
        where = ("(tier='A' OR (tier='B' AND EXISTS "
                 "(SELECT 1 FROM evidence e WHERE e.feature_id=candidates.feature_id AND e.stage='sonar')))")
    q = f"SELECT * FROM candidates WHERE {where} ORDER BY score DESC"
    if limit:
        q += f" LIMIT {int(limit)}"
    rows = con.execute(q).fetchall()
    print(f"auditing {len(rows)} candidates", flush=True)

    def work(row):
        r = dict(row)
        fid = r["feature_id"]
        c = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
        c.row_factory = sqlite3.Row
        e = c.execute(
            "SELECT payload FROM evidence WHERE feature_id=? AND stage='sonar' ORDER BY fetched_at DESC LIMIT 1",
            (fid,),
        ).fetchone()
        c.close()
        son = json.loads(e["payload"]) if e else {}
        try:
            arr = ncei_patch(r["lat"], r["lng"]) if son.get("provider") == "ncei" else gmrt_patch(r["lat"], r["lng"])[0]
            m = shape_metrics(arr, r["lat"], r["lng"])
            return fid, m or {"ok": False, "reason": "no_shape"}
        except Exception as exc:
            return fid, {"ok": False, "reason": repr(exc)[:120]}

    counts = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, (fid, m) in enumerate(pool.map(work, rows), 1):
            put_evidence(con, fid, "shape", m, "sonar_shape")
            tier = retier_one(con, fid)
            counts[tier] = counts.get(tier, 0) + 1
            if i % 25 == 0:
                con.commit()
                print(f"  {i}/{len(rows)} · {counts}", flush=True)
    con.commit()
    publish(con)
    print(f"shape audit done: {counts}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--include-b", action="store_true")
    args = ap.parse_args()
    main(args.workers, args.limit, args.include_b)
