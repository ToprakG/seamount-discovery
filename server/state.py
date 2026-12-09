"""Shared scan state and async event bus for the live server."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RESEARCH_DIR = DATA_DIR / "research"
HISTORY_PATH = DATA_DIR / "scan_history.jsonl"
for p in (DATA_DIR, RESEARCH_DIR, RESEARCH_DIR / "daily"):
    p.mkdir(parents=True, exist_ok=True)

OCEAN_KM2 = 361_000_000.0
BASE_SCANNED_KM2 = 142_850_400.0


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventBus:
    """Small in-process pub/sub for SSE subscribers."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=250)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: dict) -> None:
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass


@dataclass
class ScanState:
    scanned_km2: float = BASE_SCANNED_KM2
    percent: float = 39.5
    candidates: int = 1284
    next_id: int = 430
    sector_index: int = 0
    sector: dict = field(default_factory=lambda: {
        "index": 0,
        "name": "South Pacific Basin",
        "lat": -34.2,
        "lng": -148.9,
        "tile": "T0000",
    })
    tile: dict = field(default_factory=lambda: {
        "id": "T0000",
        "lat": -34.2,
        "lng": -148.9,
        "size_deg": 5.0,
        "area_km2": 1_230_000.0,
    })
    tiles_scanned: int = 0
    total_tiles: int = 2160
    discoveries: list[dict] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)
    seen_cells: set[str] = field(default_factory=set)
    scan_rate_km2_s: float = 500_000.0
    started_at: float = field(default_factory=time.time)
    last_event_at: float = field(default_factory=time.time)
    mode: str = "synthetic"
    filter_stats: dict = field(default_factory=lambda: {
        "components": 0,
        "shape_pass": 0,
        "linear_reject": 0,
        "gaussian_reject": 0,
        "catalog_reject": 0,
        "sonar_reject": 0,
        "confidence_reject": 0,
        "throttled": 0,
        "emitted": 0,
        "by_reason": {},
    })
    shadow_stats: dict = field(default_factory=lambda: {
        "components": 0,
        "morph_pass": 0,
        "catalog_reject": 0,
        "conf_035": 0,
        "conf_050": 0,
        "refit_050": 0,
        "refit_060": 0,
    })

    def bump_filter(self, key: str, n: int = 1) -> None:
        self.filter_stats[key] = int(self.filter_stats.get(key, 0)) + n

    def bump_shadow(self, key: str, n: int = 1) -> None:
        self.shadow_stats[key] = int(self.shadow_stats.get(key, 0)) + n

    def bump_reason(self, reason: str) -> None:
        by_reason = self.filter_stats.setdefault("by_reason", {})
        by_reason[reason] = int(by_reason.get(reason, 0)) + 1

    def update_percent(self) -> None:
        self.percent = max(
            0.0,
            min(
                99.9,
                39.5 + (self.scanned_km2 - BASE_SCANNED_KM2) / OCEAN_KM2 * 100.0,
            ),
        )

    def snapshot(self) -> dict:
        self.update_percent()
        return {
            "scanned": round(self.scanned_km2),
            "percent": round(self.percent, 2),
            "candidates": len(self.seen_cells),
            "unique_found": len(self.seen_cells),
            "tiles": self.tiles_scanned,
            "total_tiles": self.total_tiles,
            "sector": self.sector,
            "tile": self.tile,
            "mode": self.mode,
            "uptime_s": round(time.time() - self.started_at, 1),
            "filters": self.filter_stats,
            "shadow": self.shadow_stats,
        }

    @staticmethod
    def feature_id(lat: float, lng: float) -> str:
        """Stable, human-readable ID for a deduplicated feature (~110 m grid)."""
        import hashlib
        key = f"{lat:.3f},{lng:.3f}".encode()
        return "sm-" + hashlib.sha1(key).hexdigest()[:12]

    @staticmethod
    def cell_key(lat: float, lng: float, size_deg: float = 0.05) -> str:
        return f"{round(lat / size_deg)}:{round(lng / size_deg)}"

    def is_seen(self, lat: float, lng: float) -> bool:
        return self.cell_key(lat, lng) in self.seen_cells

    def mark_seen(self, lat: float, lng: float) -> None:
        self.seen_cells.add(self.cell_key(lat, lng))
        if len(self.seen_cells) % 10 == 0:
            self._save_seen()

    def _save_seen(self) -> None:
        try:
            (DATA_DIR / "seen_cells.json").write_text(
                json.dumps(sorted(self.seen_cells)), encoding="utf-8"
            )
        except OSError:
            pass

    def load_seen(self) -> None:
        path = DATA_DIR / "seen_cells.json"
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                self.seen_cells = set(str(x) for x in data)
                print(f"[state] loaded {len(self.seen_cells)} unique candidate cells", flush=True)
        except (OSError, json.JSONDecodeError):
            pass

    def load_reconciled(self) -> None:
        """Load the batch-verified candidate table, if one exists."""
        path = DATA_DIR / "candidates" / "reconciled.jsonl"
        if not path.exists():
            return
        items = []
        try:
            with path.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    try:
                        items.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except OSError:
            return
        novel = [r for r in items if r.get("status") in ("novel_candidate", "review")]
        for r in items:
            try:
                self.seen_cells.add(self.cell_key(float(r["lat"]), float(r["lng"])))
            except (KeyError, TypeError, ValueError):
                continue
        novel.sort(key=lambda r: -float(r.get("confidence") or 0.0))
        for r in novel[:200]:
            ver = r.get("verification") or {}
            mb = ver.get("sonar_coverage_fraction")
            tid = ver.get("tid_direct_fraction")
            if mb is None and tid is None:
                sonar = "verification pending"
            else:
                mb_pct = round((mb or 0) * 100)
                tid_label = "TID pending" if tid is None else f"{round(tid * 100)}% direct TID"
                sonar = f"{mb_pct}% public multibeam · {tid_label}"
            context = r.get("impact_context") or {}
            self.discoveries.append({
                "id": r.get("id") or 0,
                "feature_id": r.get("feature_id") or self.feature_id(float(r["lat"]), float(r["lng"])),
                "lat": r.get("lat"),
                "lng": r.get("lng"),
                "height": r.get("height") or 0,
                "vgg": r.get("vgg") or 0,
                "status": "candidate",
                "sonar": sonar,
                "impact": context.get("text") or r.get("impact") or "context layers not loaded",
                "depth": r.get("depth") or 0,
                "confidence": r.get("confidence") or 0,
                "sector": r.get("sector") or "reconciled",
                "tile": r.get("tile") or "reconciled",
                "verification": ver,
            })
        print(
            f"[state] loaded {len(items)} reconciled candidates; "
            f"{len(novel)} novel/review records",
            flush=True,
        )

    def record_discovery(self, d: dict) -> None:
        self.discoveries.insert(0, d)
        del self.discoveries[600:]
        self.candidates += 1
        self.last_event_at = time.time()
        self._append_history({"kind": "discovery", "at": utc_now(), "data": d})

    def record_failure(self, f: dict) -> None:
        self.failures.append(f)
        del self.failures[:-8000]
        self.last_event_at = time.time()
        self._append_history({"kind": "failure", "at": utc_now(), "data": f})

    def _append_history(self, payload: dict) -> None:
        try:
            with HISTORY_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, separators=(",", ":")) + "\n")
        except OSError:
            pass

    def failures_by_reason(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.failures:
            reason = str(f.get("reason", "unknown"))
            counts[reason] = counts.get(reason, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))
