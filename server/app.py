"""FastAPI app: static telemetry console + SSE scan stream + research API."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from .daily import DailyResearchLoop
from .scanner import ScanEngine
from .state import DATA_DIR, EventBus, ScanState

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "index.html"

bus = EventBus()
state = ScanState()
scanner = ScanEngine(bus, state)
daily = DailyResearchLoop(state, scanner.make_tile)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("SEAMOUNT_NO_SCAN", "0") == "1":
        tasks = []
    else:
        tasks = [
            asyncio.create_task(scanner.run_forever()),
            asyncio.create_task(daily.run_forever()),
        ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()


app = FastAPI(title="ABYSS Seamount Scanner", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, separators=(',', ':'))}\n\n"


async def event_stream(request: Request):
    queue = bus.subscribe()
    try:
        yield "retry: 2000\n\n"
        yield _sse({"type": "metrics", "data": state.snapshot()})
        yield _sse({"type": "sector", "data": state.sector})
        while True:
            if await request.is_disconnected():
                break
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
                yield _sse(event)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
    finally:
        bus.unsubscribe(queue)


@app.get("/")
async def index():
    if FRONTEND.exists():
        return FileResponse(FRONTEND, media_type="text/html")
    return JSONResponse({"error": "frontend/index.html not found"}, status_code=404)


@app.get("/v1/stream")
async def stream(request: Request):
    return StreamingResponse(
        event_stream(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Access-Control-Allow-Origin": "*",
        },
    )


@app.get("/v1/metrics")
async def metrics():
    return JSONResponse(state.snapshot())


@app.get("/v1/filters")
async def filters():
    """Explainable false-positive filter funnel for the current run."""
    profile = os.environ.get("SEAMOUNT_FILTER_PROFILE", "current").strip().lower()
    shape = "aspect <= 2.5, circularity >= 0.35, Jaccard >= 0.60"
    linear = "structure-tensor coherence > 0.70 with aspect > 1.8"
    gaussian = "R2 >= 0.35, center fraction >= 0.45, axis ratio >= 0.30"
    if profile == "recall":
        shape = "aspect <= 3.5, circularity >= 0.35, Jaccard >= 0.60"
        linear = "structure-tensor coherence > 0.85 with aspect > 1.8"
        gaussian = "R2 >= 0.30, center fraction >= 0.35, axis ratio >= 0.30"
    elif profile == "balanced":
        shape = "aspect <= 3.0, circularity >= 0.35, Jaccard >= 0.60"
        linear = "structure-tensor coherence > 0.80 with aspect > 1.8"
        gaussian = "R2 >= 0.35, center fraction >= 0.40, axis ratio >= 0.30"
    return JSONResponse({
        "tiles": state.tiles_scanned,
        "profile": profile,
        "confidence_mode": scanner.confidence_mode,
        "confidence_threshold": scanner.confidence_threshold,
        "require_sonar": scanner.require_sonar,
        "filters": state.filter_stats,
        "shadow": state.shadow_stats,
        "rules": {
            "amplitude": ">= 12 E (3x local MAD; lower in depth-adaptive mode)",
            "area": ">= 30 km2 sub-km / 50 km2 standard",
            "shape": shape,
            "linear_fabric": linear,
            "gaussian": gaussian,
            "chain": ">= 4 aligned similar-aspect candidates within 60 km / 15 deg",
            "catalog": "SIO/KW match within scaled radius and height ratio 0.5-2.0",
            "sonar": "GEBCO TID 10-17 at >=1 of 5 points, or GMRT/NCEI/DCDB coverage >=5%",
            "confidence": f"{scanner.confidence_mode} score >= {scanner.confidence_threshold:.2f}",
        },
    })


@app.get("/v1/verify")
async def verify_probe(lat: float, lng: float, radius_km: float = 10.0):
    """Operator probe for the live verification stack."""
    res = await asyncio.to_thread(scanner.verifier.verify, lat, lng, radius_km)
    return JSONResponse(res.as_dict())


RECONCILED = DATA_DIR / "candidates" / "reconciled.jsonl"


def _load_reconciled() -> list[dict]:
    rows = []
    if not RECONCILED.exists():
        return rows
    with RECONCILED.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    for r in rows:
        if not r.get("feature_id"):
            try:
                r["feature_id"] = ScanState.feature_id(float(r["lat"]), float(r["lng"]))
            except (KeyError, TypeError, ValueError):
                pass
    return rows


@app.get("/v1/stats")
async def stats():
    """Authoritative counts from the reconciled table."""
    rows = await asyncio.to_thread(_load_reconciled)
    counts: dict[str, int] = {}
    for r in rows:
        s = r.get("status") or "unknown"
        counts[s] = counts.get(s, 0) + 1
    return JSONResponse({"total": len(rows), "by_status": counts})


@app.get("/v1/review")
async def review(limit: int = 100, status: str = "novel_candidate"):
    """Priority queue for human review (highest confidence first)."""
    rows = await asyncio.to_thread(_load_reconciled)
    rows = [r for r in rows if (r.get("status") or "") == status]
    rows.sort(key=lambda r: -float(r.get("confidence") or 0.0))
    return JSONResponse({"status": status, "count": len(rows), "items": rows[:max(1, min(limit, 1000))]})


@app.get("/v1/export/reconciled.geojson")
async def export_geojson():
    rows = await asyncio.to_thread(_load_reconciled)
    feats = []
    for r in rows:
        try:
            lat, lng = float(r["lat"]), float(r["lng"])
        except (KeyError, TypeError, ValueError):
            continue
        v = r.get("verification") or {}
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lng, lat]},
            "properties": {
                "feature_id": r.get("feature_id"),
                "status": r.get("status"),
                "height_m": r.get("height"),
                "confidence": r.get("confidence"),
                "vgg_e": r.get("vgg"),
                "depth_m": r.get("depth"),
                "catalog": (r.get("catalog_match") or {}).get("name"),
                "sonar_fraction": v.get("sonar_coverage_fraction"),
                "tid_direct_fraction": v.get("tid_direct_fraction"),
                "verification_status": v.get("status"),
            },
        })
    return Response(
        content=json.dumps({"type": "FeatureCollection", "features": feats}),
        media_type="application/geo+json",
    )


@app.get("/v1/export/reconciled.csv")
async def export_csv():
    import csv
    import io
    rows = await asyncio.to_thread(_load_reconciled)
    buf = io.StringIO()
    fields = ["feature_id", "lat", "lng", "status", "height", "confidence", "vgg",
              "depth", "catalog", "sonar_fraction", "tid_direct", "verification"]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for r in rows:
        v = r.get("verification") or {}
        writer.writerow({
            "feature_id": r.get("feature_id"),
            "lat": r.get("lat"),
            "lng": r.get("lng"),
            "status": r.get("status"),
            "height": r.get("height"),
            "confidence": r.get("confidence"),
            "vgg": r.get("vgg"),
            "depth": r.get("depth"),
            "catalog": (r.get("catalog_match") or {}).get("name"),
            "sonar_fraction": v.get("sonar_coverage_fraction"),
            "tid_direct": v.get("tid_direct_fraction"),
            "verification": v.get("status"),
        })
    return Response(content=buf.getvalue(), media_type="text/csv")


VIDEO_PAGE = ROOT / "frontend" / "video.html"


@app.get("/video")
async def video_page():
    return FileResponse(VIDEO_PAGE)


@app.get("/video_assets/focus_profile.png")
async def video_focus_profile():
    return FileResponse(ROOT / "frontend" / "video_focus_profile.png")


@app.get("/search")
async def search_page():
    # The pipeline panel now lives on the home page.
    return RedirectResponse(url="/", status_code=307)


@app.get("/v1/map/layers")
async def map_layers():
    """Three globe layers: verified 15, credible 222, unmapped 9,442."""
    import csv
    import sqlite3
    base = DATA_DIR / "candidates"

    def rows(name):
        p = base / name
        if not p.exists():
            return []
        with p.open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    reviews = {}
    for name in ("tier_a_review.csv", "expanded_review.csv"):
        for r in rows(name):
            reviews.setdefault(r["feature_id"], r)

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    regional = {}
    for r in rows("regional_coverage.csv"):
        reg = {
            "emodnet_n": num(r.get("emodnet_n")) or 0,
            "emodnet_km": num(r.get("emodnet_km")),
            "jamstec_n": num(r.get("jamstec_n")) or 0,
            "jamstec_km": num(r.get("jamstec_km")),
            "usgs_n": num(r.get("usgs_n")) or 0,
            "usgs_km": num(r.get("usgs_km")),
            "niwa_n": num(r.get("niwa_n")) or 0,
            "niwa_km": num(r.get("niwa_km")),
            "ga_m": num(r.get("ga_m")),
        }
        if any(reg[k] for k in ("emodnet_n", "jamstec_n", "usgs_n", "niwa_n")) or reg["ga_m"] is not None:
            regional[r["feature_id"]] = reg

    measurements = {}
    for r in rows("regional_measurements.csv"):
        measurements[r["feature_id"]] = {
            "dataset": r.get("dataset") or "",
            "relief_m": num(r.get("relief_m")),
            "peak_offset_km": num(r.get("peak_offset_km")),
            "valid_fraction": num(r.get("valid_fraction")),
            "status": r.get("status") or "no_data",
            "reason": r.get("reason") or "",
        }
    for fid, reg in regional.items():
        if fid in measurements:
            reg["measurement"] = measurements[fid]

    def enrich(r):
        m = reviews.get(r["feature_id"], {})
        lat = float(r["lat"]); lng = float(r["lng"])
        return {
            "feature_id": r["feature_id"], "lat": lat, "lng": lng,
            "height": float(m.get("height") or m.get("height_m") or 0),
            "catalog_km": float(m.get("catalog_gap_km") or m.get("catalog_km") or 0) or None,
            "score": float(m.get("score") or 0),
            "provider": m.get("sonar_provider") or m.get("provider") or "ncei",
            "priority": m.get("priority") or "review",
            "regional": regional.get(r["feature_id"]),
        }

    verified = [enrich(r) for r in rows("final_15.csv")]
    credible = [enrich(r) for r in rows("cross_grid.csv")]
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    unmapped = []
    for r in con.execute(
        """SELECT feature_id, lat, lng, height, catalog_km FROM candidates c
           WHERE NOT EXISTS (SELECT 1 FROM evidence e
                             WHERE e.feature_id=c.feature_id AND e.stage='sonar')
             AND (catalog_km IS NULL OR catalog_km > 10)"""
    ):
        unmapped.append({"feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
                         "height": r["height"], "catalog_km": r["catalog_km"]})
    con.close()
    return JSONResponse({"verified": verified, "credible": credible, "unmapped": unmapped,
                         "counts": {"verified": len(verified), "credible": len(credible),
                                    "unmapped": len(unmapped)}})


@app.get("/v1/video/data")
async def video_data():
    """Compact dataset bundle for the 20-second animatic."""
    import csv
    import sqlite3

    base = DATA_DIR / "candidates"
    con = sqlite3.connect(DATA_DIR / "pipeline.sqlite3")
    con.row_factory = sqlite3.Row
    all_points = [
        {"feature_id": r["feature_id"], "lat": r["lat"], "lng": r["lng"],
         "height": r["height"], "tier": r["tier"], "score": r["score"]}
        for r in con.execute("SELECT feature_id,lat,lng,height,tier,score FROM candidates")
    ]
    con.close()

    def rows(name):
        p = base / name
        return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []

    review = rows("review_set_35.csv")
    targets = rows("unmapped_targets_strict.csv")
    focus = next((r for r in rows("audit_survivors.csv") if r["feature_id"] == "sm-00f7478069cd"), None)
    return JSONResponse({"all": all_points, "review": review, "targets": targets, "focus": focus,
                         "counts": {"all": len(all_points), "review": len(review), "targets": len(targets)}})


@app.get("/v1/audit")
async def audit_summary():
    """Independent random-audit summary (non-sonar pool)."""
    path = DATA_DIR / "candidates" / "random_audit_combined.json"
    if not path.exists():
        return JSONResponse({"available": False, "reason": "audit not run"})
    return JSONResponse(json.loads(path.read_text(encoding="utf-8")))


@app.get("/v1/tier-a")
async def tier_a_points():
    """All Tier-A points for the globe, with a finalist flag."""
    import csv
    path = DATA_DIR / "candidates" / "tier_a_review.csv"
    finals = set()
    fpath = DATA_DIR / "candidates" / "final_15.csv"
    if fpath.exists():
        with fpath.open(encoding="utf-8") as fh:
            finals = {r["feature_id"] for r in csv.DictReader(fh)}
    items = []
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    items.append({
                        "feature_id": r["feature_id"],
                        "lat": float(r["lat"]),
                        "lng": float(r["lng"]),
                        "height": float(r.get("height_m") or 0),
                        "catalog_km": None if r.get("catalog_gap_km") in (None, "") else float(r["catalog_gap_km"]),
                        "score": float(r.get("score") or 0),
                        "priority": r.get("priority") or "review",
                        "provider": r.get("sonar_provider") or "",
                        "final": r["feature_id"] in finals,
                    })
                except (KeyError, ValueError):
                    continue
    items.sort(key=lambda x: (not x["final"], -x["score"]))
    return JSONResponse({"count": len(items), "items": items})


@app.get("/v1/search/live")
async def search_live():
    path = DATA_DIR / "live.json"
    if not path.exists():
        return JSONResponse({"summary": {}, "recent": [], "tiers": {}})
    return JSONResponse(json.loads(path.read_text(encoding="utf-8")))


@app.get("/docs/{name}")
async def docs_file(name: str):
    path = ROOT / "docs" / name
    if not path.exists() or path.suffix not in (".md", ".txt"):
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path, media_type="text/plain; charset=utf-8")


@app.get("/v1/discoveries")
async def discoveries():
    return JSONResponse({"count": len(state.discoveries), "items": state.discoveries[:100]})


@app.get("/v1/research/latest")
async def research_latest():
    latest = daily.latest()
    if not latest:
        return JSONResponse({"error": "no daily report yet"}, status_code=404)
    return JSONResponse(latest)


@app.post("/v1/research/run")
async def research_run():
    """Trigger a fresh daily memo (useful for demos and operator retries)."""
    payload = await asyncio.to_thread(daily.run_once, True)
    return JSONResponse(payload)


@app.get("/v1/research/memo")
async def research_memo():
    latest = daily.latest()
    if not latest:
        return JSONResponse({"error": "no daily report yet"}, status_code=404)
    path = Path(latest.get("memo_path", ""))
    if not path.exists():
        return JSONResponse({"error": "memo file missing"}, status_code=404)
    return FileResponse(path, media_type="text/markdown")


@app.get("/v1/research/ideas")
async def research_ideas():
    path = DATA_DIR / "research" / "ideas.jsonl"
    if not path.exists():
        return JSONResponse({"items": []})
    items = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return JSONResponse({"items": items[-200:]})


@app.get("/health")
async def health():
    return JSONResponse({
        "ok": True,
        "mode": state.mode,
        "tiles": state.tiles_scanned,
        "candidates": len(state.seen_cells),
        "subscribers": len(bus._subscribers),  # diagnostic only
    })


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)
