"""India_GTFS catalog browser and admin ZIP feed importer endpoints."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.config import ROOT_DIR
from app.db.client import get_db
from app.db.gtfs_importer import import_gtfs_zip
from app.routing.graph import invalidate_graph_cache
from app.security.auth import require_admin

router = APIRouter(prefix="/api", tags=["gtfs"])

INDIA_GTFS_DIR = ROOT_DIR / "external" / "India_GTFS"
FEEDS_JSON_PATH = INDIA_GTFS_DIR / "feeds.json"


def _load_feeds_catalog() -> tuple[str | None, list[dict[str, Any]]]:
    if not FEEDS_JSON_PATH.exists():
        return None, []
    raw = json.loads(FEEDS_JSON_PATH.read_text(encoding="utf-8"))
    return raw.get("generated"), list(raw.get("feeds", []))


class AdminGtfsImportRequest(BaseModel):
    feed_id: str = Field(..., min_length=2, max_length=80)
    city_id: str = Field(default="india", min_length=2, max_length=40)
    max_routes: int = Field(default=30, ge=1, le=200)


@router.get("/gtfs/feeds")
async def list_india_gtfs_feeds(
    q: str = Query(default="", max_length=80),
    state: str = Query(default="", max_length=60),
    mode: str = Query(default="", max_length=32),
    local_only: bool = Query(default=False),
) -> dict[str, Any]:
    """Browse the integrated India_GTFS catalog (104 feeds across 27 states/UTs)."""
    generated, feeds = _load_feeds_catalog()
    q_low = q.strip().lower()
    state_low = state.strip().lower()
    mode_low = mode.strip().lower()

    results: list[dict[str, Any]] = []
    states_set: set[str] = set()
    for f in feeds:
        st = str(f.get("state", ""))
        if st:
            states_set.add(st)

        rel_path = str(f.get("path") or "")
        local_exists = bool(rel_path and (INDIA_GTFS_DIR / rel_path).is_file())
        if local_only and not local_exists:
            continue
        if state_low and st.lower() != state_low:
            continue
        modes_list = [str(m).lower() for m in f.get("modes", [])]
        if mode_low and mode_low not in modes_list:
            continue
        if q_low:
            haystack = " ".join(
                [
                    str(f.get("id", "")),
                    str(f.get("name", "")),
                    st,
                    " ".join(f.get("agencies", [])),
                ]
            ).lower()
            if q_low not in haystack:
                continue

        results.append(
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "state": st,
                "path": rel_path,
                "modes": f.get("modes", []),
                "agencies": f.get("agencies", []),
                "routes": f.get("routes"),
                "stops": f.get("stops"),
                "trips": f.get("trips"),
                "service_start": f.get("service_start"),
                "service_end": f.get("service_end"),
                "has_realtime": bool(f.get("realtime")),
                "local_zip_available": local_exists,
            }
        )

    return {
        "generated": generated,
        "total_catalog_feeds": len(feeds),
        "count": len(results),
        "states": sorted(states_set),
        "feeds": results,
    }


@router.post("/admin/gtfs/import")
async def admin_import_india_gtfs_feed(
    payload: AdminGtfsImportRequest,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Import a local India_GTFS ZIP archive into MongoDB (capped by max_routes for responsiveness)."""
    _, feeds = _load_feeds_catalog()
    feed = next((f for f in feeds if f.get("id") == payload.feed_id.strip()), None)
    if feed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GTFS feed_id not found in catalog.")

    rel_path = str(feed.get("path") or "")
    zip_path = (INDIA_GTFS_DIR / rel_path).resolve()
    if not rel_path or not zip_path.is_file() or not str(zip_path).startswith(str(INDIA_GTFS_DIR.resolve())):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local GTFS ZIP archive not found.")

    safe_prefix = re.sub(r"[^A-Za-z0-9]+", "_", str(feed["id"]).upper()).strip("_")
    counts = await import_gtfs_zip(
        db=db,
        zip_path=zip_path,
        city_id=payload.city_id.strip().lower(),
        feed_prefix=f"IGTFS_{safe_prefix}_",
        max_routes=payload.max_routes,
        is_sample_data=False,
    )
    invalidate_graph_cache()
    return {
        "status": "imported",
        "feed_id": feed["id"],
        "feed_name": feed["name"],
        "counts": counts,
    }
