"""Reusable GTFS feed importer converting standard GTFS directories and ZIP feeds into MongoDB documents."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
from pathlib import Path
from typing import Any, Callable, Iterable
import zipfile

from pymongo import UpdateOne

from app.db.client import ensure_collections_and_indexes

GTFS_ROUTE_TYPE_MAP: dict[str, tuple[str, str]] = {
    "0": ("metro", "#2563EB"),
    "1": ("metro", "#E11D48"),
    "2": ("train", "#0F766E"),
    "3": ("bus", "#EA580C"),
    "4": ("bus", "#0284C7"),
    "100": ("train", "#0F766E"),
    "109": ("mmts", "#7C3AED"),
    "400": ("metro", "#2563EB"),
    "401": ("metro", "#E11D48"),
    "700": ("bus", "#EA580C"),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_gtfs_time_mins(time_str: str) -> int | None:
    """Convert HH:MM:SS (supporting >24h GTFS times) into total minutes, or None if blank."""
    cleaned = time_str.strip()
    if not cleaned or ":" not in cleaned:
        return None
    parts = [int(p) for p in cleaned.split(":")]
    return parts[0] * 60 + parts[1]


def _resolve_segment_times(seq_rows: list[tuple[int, str, int | None]]) -> list[int]:
    """Compute positive segment travel times, gracefully interpolating blank GTFS timepoints."""
    times: list[int | None] = [row[2] for row in seq_rows]
    # Forward-fill / interpolate missing times
    last_known: int | None = None
    for idx, t in enumerate(times):
        if t is not None:
            last_known = t
        elif last_known is not None:
            times[idx] = last_known + 2
            last_known = times[idx]
        else:
            times[idx] = idx * 2

    resolved: list[int] = []
    for i in range(len(times) - 1):
        t0 = times[i] or 0
        t1 = times[i + 1] or (t0 + 2)
        resolved.append(max(1, t1 - t0))
    return resolved


def _parse_gtfs_streams(
    open_csv: Callable[[str], Iterable[dict[str, str]] | None],
    city_id: str = "hyderabad",
    is_sample_data: bool = False,
    prefix: str = "GTFS_",
    max_routes: int | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Parse stops.txt, routes.txt, trips.txt, stop_times.txt, transfers.txt into app schema."""
    now = _now_iso()

    stops: list[dict[str, Any]] = []
    stop_modes: dict[str, set[str]] = {}

    raw_routes: dict[str, dict[str, Any]] = {}
    routes_iter = open_csv("routes.txt")
    if routes_iter is None:
        raise FileNotFoundError("routes.txt is missing from GTFS feed.")

    for row in routes_iter:
        raw_id = row["route_id"].strip()
        rid = f"{prefix}{raw_id}"
        rtype = row.get("route_type", "3").strip()
        mode, default_color = GTFS_ROUTE_TYPE_MAP.get(rtype, ("bus", "#EA580C"))
        color = row.get("route_color", "").strip()
        if color and not color.startswith("#"):
            color = f"#{color}"
        raw_routes[raw_id] = {
            "route_id": rid,
            "city_id": city_id,
            "name": (row.get("route_long_name") or row.get("route_short_name") or rid).strip(),
            "mode": mode,
            "line_code": (row.get("route_short_name") or rid).strip()[:32],
            "operator": (row.get("agency_id") or "GTFS Operator").strip()[:80],
            "color": color or default_color,
            "active": True,
            "bidirectional": False,
            "is_sample_data": is_sample_data,
            "updated_at": now,
        }
        if max_routes is not None and len(raw_routes) >= max_routes:
            break

    trips_by_route: dict[str, list[str]] = {}
    trip_to_route: dict[str, str] = {}
    trips_iter = open_csv("trips.txt")
    if trips_iter is None:
        raise FileNotFoundError("trips.txt is missing from GTFS feed.")
    for row in trips_iter:
        raw_rid = row["route_id"].strip()
        if raw_rid not in raw_routes:
            continue
        tid = row["trip_id"].strip()
        trip_to_route[tid] = raw_rid
        trips_by_route.setdefault(raw_rid, []).append(tid)

    stop_times_by_trip: dict[str, list[tuple[int, str, int | None]]] = {}
    st_iter = open_csv("stop_times.txt")
    if st_iter is None:
        raise FileNotFoundError("stop_times.txt is missing from GTFS feed.")
    for row in st_iter:
        tid = row["trip_id"].strip()
        raw_rid = trip_to_route.get(tid)
        if not raw_rid:
            continue
        seq = int(row["stop_sequence"])
        sid = f"{prefix}{row['stop_id'].strip()}"
        dep_mins = _parse_gtfs_time_mins(row.get("departure_time") or row.get("arrival_time") or "")
        stop_times_by_trip.setdefault(tid, []).append((seq, sid, dep_mins))
        stop_modes.setdefault(sid, set()).add(raw_routes[raw_rid]["mode"])

    # Determine which stops are actually referenced by selected routes
    routes: list[dict[str, Any]] = []
    schedules: list[dict[str, Any]] = []
    used_stop_ids: set[str] = set()
    for raw_rid, route_doc in raw_routes.items():
        trip_ids = trips_by_route.get(raw_rid, [])
        if not trip_ids:
            continue
        rep_trip = sorted(trip_ids, key=lambda t: len(stop_times_by_trip.get(t, [])), reverse=True)[0]
        seq_rows = sorted(stop_times_by_trip.get(rep_trip, []), key=lambda x: x[0])
        if len(seq_rows) < 2:
            continue

        route_stop_ids = [item[1] for item in seq_rows]
        route_doc["stop_ids"] = route_stop_ids
        used_stop_ids.update(route_stop_ids)
        routes.append(route_doc)

        segment_times = _resolve_segment_times(seq_rows)
        first_deps = sorted(
            t0
            for t in trip_ids
            if stop_times_by_trip.get(t)
            for t0 in [stop_times_by_trip[t][0][2]]
            if t0 is not None
        )
        headway = 15
        if len(first_deps) >= 2:
            diffs = [
                first_deps[i + 1] - first_deps[i]
                for i in range(len(first_deps) - 1)
                if first_deps[i + 1] > first_deps[i]
            ]
            if diffs:
                headway = max(1, round(sum(diffs) / len(diffs)))

        first_hhmm = f"{(first_deps[0] // 60) % 24:02d}:{first_deps[0] % 60:02d}" if first_deps else "06:00"
        last_hhmm = f"{(first_deps[-1] // 60) % 24:02d}:{first_deps[-1] % 60:02d}" if first_deps else "22:30"

        schedules.append(
            {
                "schedule_id": f"SCH_{route_doc['route_id']}",
                "city_id": city_id,
                "route_id": route_doc["route_id"],
                "headway_mins": headway,
                "first_departure": first_hhmm,
                "last_departure": last_hhmm,
                "service_days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                "segment_times_mins": segment_times,
                "is_sample_data": is_sample_data,
                "updated_at": now,
            }
        )

    stops_iter = open_csv("stops.txt")
    if stops_iter is None:
        raise FileNotFoundError("stops.txt is missing from GTFS feed.")
    for row in stops_iter:
        sid = f"{prefix}{row['stop_id'].strip()}"
        if max_routes is not None and sid not in used_stop_ids:
            continue
        modes = sorted(stop_modes.get(sid, {"bus"}))
        stops.append(
            {
                "stop_id": sid,
                "city_id": city_id,
                "name": row["stop_name"].strip(),
                "aliases": [row["stop_code"].strip()] if row.get("stop_code") else [],
                "modes": modes,
                "zone": row.get("zone_id", "").strip(),
                "landmark": row.get("stop_desc", "").strip(),
                "is_interchange": len(modes) > 1,
                "accessible": row.get("wheelchair_boarding", "1").strip() != "2",
                "location": {
                    "type": "Point",
                    "coordinates": [float(row["stop_lon"]), float(row["stop_lat"])],
                },
                "is_sample_data": is_sample_data,
                "updated_at": now,
            }
        )

    transfers: list[dict[str, Any]] = []
    transfers_iter = open_csv("transfers.txt")
    if transfers_iter is not None:
        for idx, row in enumerate(transfers_iter, start=1):
            from_sid = f"{prefix}{row['from_stop_id'].strip()}"
            to_sid = f"{prefix}{row['to_stop_id'].strip()}"
            if max_routes is not None and (from_sid not in used_stop_ids or to_sid not in used_stop_ids):
                continue
            walk_secs = int(row.get("min_transfer_time") or 240)
            walk_mins = max(1, round(walk_secs / 60))
            transfers.append(
                {
                    "transfer_id": f"{prefix}TR_{idx}",
                    "city_id": city_id,
                    "from_stop_id": from_sid,
                    "to_stop_id": to_sid,
                    "walk_mins": walk_mins,
                    "distance_m": walk_mins * 75,
                    "is_paid_area_interchange": row.get("transfer_type", "2").strip() == "1",
                    "bidirectional": True,
                    "notes": "Imported from GTFS transfers.txt",
                    "is_sample_data": is_sample_data,
                    "updated_at": now,
                }
            )

    return {
        "stops": stops,
        "routes": routes,
        "schedules": schedules,
        "transfers": transfers,
    }


def parse_gtfs_directory(
    gtfs_dir: Path,
    city_id: str = "hyderabad",
    is_sample_data: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """Parse extracted GTFS directory files into app MongoDB document lists."""
    open_handles: list[Any] = []

    def _open_csv(filename: str) -> Iterable[dict[str, str]] | None:
        path = gtfs_dir / filename
        if not path.exists():
            return None
        fh = path.open("r", encoding="utf-8-sig", newline="")
        open_handles.append(fh)
        return csv.DictReader(fh)

    try:
        return _parse_gtfs_streams(_open_csv, city_id=city_id, is_sample_data=is_sample_data)
    finally:
        for fh in open_handles:
            fh.close()


def parse_gtfs_zip(
    zip_path: Path,
    city_id: str = "india",
    feed_prefix: str = "GTFS_",
    max_routes: int | None = 50,
    is_sample_data: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """Parse a GTFS .zip archive (such as India_GTFS feeds) directly without extracting to disk."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        open_handles: list[Any] = []

        def _open_csv(filename: str) -> Iterable[dict[str, str]] | None:
            if filename not in names:
                return None
            raw = zf.open(filename, "r")
            wrapper = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            open_handles.append(wrapper)
            return csv.DictReader(wrapper)

        try:
            return _parse_gtfs_streams(
                _open_csv,
                city_id=city_id,
                is_sample_data=is_sample_data,
                prefix=feed_prefix,
                max_routes=max_routes,
            )
        finally:
            for fh in open_handles:
                fh.close()


async def _upsert_parsed_gtfs(db: Any, parsed: dict[str, list[dict[str, Any]]]) -> dict[str, int]:
    await ensure_collections_and_indexes(db)
    key_map = {
        "stops": "stop_id",
        "routes": "route_id",
        "schedules": "schedule_id",
        "transfers": "transfer_id",
    }
    counts: dict[str, int] = {}
    for coll_name, docs in parsed.items():
        if not docs:
            counts[coll_name] = 0
            continue
        key_field = key_map[coll_name]
        ops = [UpdateOne({key_field: d[key_field]}, {"$set": d}, upsert=True) for d in docs]
        await db[coll_name].bulk_write(ops, ordered=True)
        counts[coll_name] = len(docs)
    return counts


async def import_gtfs_directory(
    db: Any,
    gtfs_dir: Path,
    city_id: str = "hyderabad",
    is_sample_data: bool = False,
) -> dict[str, int]:
    """Parse extracted GTFS files and upsert stops, routes, schedules, and transfers into MongoDB."""
    parsed = parse_gtfs_directory(gtfs_dir, city_id=city_id, is_sample_data=is_sample_data)
    return await _upsert_parsed_gtfs(db, parsed)


async def import_gtfs_zip(
    db: Any,
    zip_path: Path,
    city_id: str = "india",
    feed_prefix: str = "GTFS_",
    max_routes: int | None = 50,
    is_sample_data: bool = False,
) -> dict[str, int]:
    """Parse a GTFS .zip feed and upsert stops, routes, schedules, and transfers into MongoDB."""
    parsed = parse_gtfs_zip(
        zip_path,
        city_id=city_id,
        feed_prefix=feed_prefix,
        max_routes=max_routes,
        is_sample_data=is_sample_data,
    )
    return await _upsert_parsed_gtfs(db, parsed)
