"""Idempotent CSV/JSON seeder using PyMongo bulk upserts for Hyderabad transit data."""

from __future__ import annotations

import asyncio
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import UpdateOne

from app.config import BACKEND_DIR, get_settings
from app.db.client import db_manager, ensure_collections_and_indexes

DEFAULT_SEED_DIR = BACKEND_DIR / "data" / "hyderabad"
INDIA_SEED_DIR = BACKEND_DIR / "data" / "india"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_bool(val: str | bool) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"1", "true", "yes", "y"}


def _split_pipe(val: str) -> list[str]:
    if not val:
        return []
    return [item.strip() for item in val.split("|") if item.strip()]


def _read_single_dir(data_dir: Path, now: str) -> dict[str, list[dict[str, Any]]]:
    """Read raw CSV/JSON documents from a single city/region seed folder."""
    with (data_dir / "cities.json").open("r", encoding="utf-8") as f:
        cities = json.load(f)
    for c in cities:
        c["updated_at"] = now

    stops: list[dict[str, Any]] = []
    with (data_dir / "stops.csv").open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            lat = float(row["lat"])
            lng = float(row["lng"])
            stops.append(
                {
                    "stop_id": row["stop_id"].strip(),
                    "city_id": row["city_id"].strip(),
                    "name": row["name"].strip(),
                    "name_te": row["name_te"].strip(),
                    "name_hi": row["name_hi"].strip(),
                    "aliases": _split_pipe(row.get("aliases", "")),
                    "modes": _split_pipe(row["modes"]),
                    "zone": row.get("zone", "").strip(),
                    "landmark": row.get("landmark", "").strip(),
                    "is_interchange": _parse_bool(row.get("is_interchange", "false")),
                    "accessible": _parse_bool(row.get("accessible", "true")),
                    "location": {"type": "Point", "coordinates": [lng, lat]},
                    "is_sample_data": True,
                    "updated_at": now,
                }
            )

    with (data_dir / "routes.json").open("r", encoding="utf-8") as f:
        routes = json.load(f)
    for r in routes:
        r["updated_at"] = now

    with (data_dir / "schedules.json").open("r", encoding="utf-8") as f:
        schedules = json.load(f)
    for s in schedules:
        s["updated_at"] = now

    with (data_dir / "fares.json").open("r", encoding="utf-8") as f:
        fares = json.load(f)
    for fare in fares:
        fare["updated_at"] = now

    transfers: list[dict[str, Any]] = []
    with (data_dir / "transfers.csv").open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            transfers.append(
                {
                    "transfer_id": row["transfer_id"].strip(),
                    "city_id": row["city_id"].strip(),
                    "from_stop_id": row["from_stop_id"].strip(),
                    "to_stop_id": row["to_stop_id"].strip(),
                    "walk_mins": int(row["walk_mins"]),
                    "distance_m": int(row["distance_m"]),
                    "is_paid_area_interchange": _parse_bool(row.get("is_paid_area_interchange", "false")),
                    "bidirectional": _parse_bool(row.get("bidirectional", "true")),
                    "notes": row.get("notes", "").strip(),
                    "is_sample_data": True,
                    "updated_at": now,
                }
            )

    with (data_dir / "ticketing_info.json").open("r", encoding="utf-8") as f:
        ticketing_info = json.load(f)
    for t in ticketing_info:
        t["updated_at"] = now

    return {
        "cities": cities,
        "stops": stops,
        "routes": routes,
        "schedules": schedules,
        "fares": fares,
        "transfers": transfers,
        "ticketing_info": ticketing_info,
    }


def load_seed_bundle(data_dir: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Read and validate CSV/JSON seed files from Hyderabad + Pan-India directories."""
    now = _now_iso()
    dirs = [data_dir] if data_dir is not None else [DEFAULT_SEED_DIR, INDIA_SEED_DIR]
    merged: dict[str, list[dict[str, Any]]] = {
        "cities": [],
        "stops": [],
        "routes": [],
        "schedules": [],
        "fares": [],
        "transfers": [],
        "ticketing_info": [],
    }
    for d in dirs:
        if not d.exists():
            continue
        part = _read_single_dir(d, now)
        for k, items in part.items():
            merged[k].extend(items)

    validate_referential_integrity(merged)
    return merged


def validate_referential_integrity(bundle: dict[str, list[dict[str, Any]]]) -> None:
    """Verify stop/route references and schedule segment counts before database writes."""
    city_ids = {c["city_id"] for c in bundle["cities"]}
    stop_ids = {s["stop_id"] for s in bundle["stops"]}
    routes_by_id = {r["route_id"]: r for r in bundle["routes"]}

    for s in bundle["stops"]:
        if s["city_id"] not in city_ids:
            raise ValueError(f"Stop {s['stop_id']} references unknown city_id {s['city_id']}")

    for r in bundle["routes"]:
        if r["city_id"] not in city_ids:
            raise ValueError(f"Route {r['route_id']} references unknown city_id {r['city_id']}")
        if len(r["stop_ids"]) < 2:
            raise ValueError(f"Route {r['route_id']} must have at least 2 stops")
        for sid in r["stop_ids"]:
            if sid not in stop_ids:
                raise ValueError(f"Route {r['route_id']} references unknown stop_id {sid}")

    for sch in bundle["schedules"]:
        route = routes_by_id.get(sch["route_id"])
        if route is None:
            raise ValueError(f"Schedule {sch['schedule_id']} references unknown route_id {sch['route_id']}")
        expected_segments = len(route["stop_ids"]) - 1
        actual_segments = len(sch["segment_times_mins"])
        if actual_segments != expected_segments:
            raise ValueError(
                f"Schedule {sch['schedule_id']} has {actual_segments} segment times, expected {expected_segments}"
            )

    for tr in bundle["transfers"]:
        if tr["from_stop_id"] not in stop_ids:
            raise ValueError(f"Transfer {tr['transfer_id']} references unknown from_stop_id {tr['from_stop_id']}")
        if tr["to_stop_id"] not in stop_ids:
            raise ValueError(f"Transfer {tr['transfer_id']} references unknown to_stop_id {tr['to_stop_id']}")


async def seed_database(db: Any, data_dir: Path | None = None) -> dict[str, dict[str, int]]:
    """Idempotently upsert all transit seed collections into MongoDB."""
    await ensure_collections_and_indexes(db)
    bundle = load_seed_bundle(data_dir)

    key_map = {
        "cities": "city_id",
        "stops": "stop_id",
        "routes": "route_id",
        "schedules": "schedule_id",
        "fares": "fare_id",
        "transfers": "transfer_id",
        "ticketing_info": "ticket_info_id",
    }

    summary: dict[str, dict[str, int]] = {}
    for collection_name, docs in bundle.items():
        key_field = key_map[collection_name]
        ops = [
            UpdateOne({key_field: doc[key_field]}, {"$set": doc}, upsert=True)
            for doc in docs
        ]
        if not ops:
            summary[collection_name] = {"upserted": 0, "matched": 0, "modified": 0, "total": 0}
            continue
        result = await db[collection_name].bulk_write(ops, ordered=True)
        summary[collection_name] = {
            "upserted": int(result.upserted_count),
            "matched": int(result.matched_count),
            "modified": int(result.modified_count),
            "total": len(docs),
        }

    # Ensure a default admin account exists with username "admin"
    existing_admin = await db["admins"].find_one({"username": "admin"}, {"_id": 1})
    if existing_admin is None:
        from app.security.user_auth import hash_password

        settings = get_settings()
        default_pass = settings.admin_password or "Admin@1234"
        now_iso = "2026-01-01T00:00:00+00:00"
        await db["admins"].insert_one(
            {
                "admin_id": "ADM_DEFAULT",
                "name": "System Admin",
                "username": "admin",
                "email": "admin@hydratransit.local",
                "password_hash": hash_password(default_pass),
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        )

    return summary


async def _run_cli() -> None:
    settings = get_settings()
    if not settings.mongodb_uri:
        raise SystemExit("MONGODB_URI is required to seed MongoDB. Check your .env file.")
    db = await db_manager.connect()
    try:
        summary = await seed_database(db)
        print(json.dumps({"status": "seeded", "database": settings.mongodb_db, "summary": summary}, indent=2))
    finally:
        await db_manager.close()


if __name__ == "__main__":
    asyncio.run(_run_cli())
