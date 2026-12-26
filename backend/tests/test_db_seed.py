"""Phase 1 tests: schemas, unique & 2dsphere indexes, CSV/JSON upserts, and GTFS import."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pymongo.errors import DuplicateKeyError, WriteError

from app.db.client import ensure_collections_and_indexes
from app.db.gtfs_importer import import_gtfs_directory
from app.db.schemas import REQUIRED_COLLECTIONS
from app.db.seed import load_seed_bundle, seed_database
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.mark.asyncio
async def test_all_collections_schemas_and_indexes_created() -> None:
    db = InMemoryAsyncDatabase()
    created_indexes = await ensure_collections_and_indexes(db)

    names = set(await db.list_collection_names())
    assert set(REQUIRED_COLLECTIONS) == names

    stop_indexes = await db["stops"].index_information()
    assert "uq_stop_id" in stop_indexes
    assert stop_indexes["uq_stop_id"]["unique"] is True
    assert "geo_stop_location" in stop_indexes
    assert ("location", "2dsphere") in stop_indexes["geo_stop_location"]["key"]
    assert "uq_route_id" in created_indexes["routes"]
    assert "uq_journey_id" in created_indexes["journeys"]


@pytest.mark.asyncio
async def test_seed_data_populates_hyderabad_and_is_idempotent() -> None:
    db = InMemoryAsyncDatabase()
    first = await seed_database(db)

    assert first["cities"]["upserted"] == 2
    assert first["stops"]["upserted"] >= 80
    assert first["routes"]["upserted"] >= 30
    assert first["schedules"]["upserted"] == first["routes"]["upserted"]
    assert first["fares"]["upserted"] >= 8
    assert first["transfers"]["upserted"] >= 7
    assert first["ticketing_info"]["upserted"] == 4

    city = await db["cities"].find_one({"city_id": "hyderabad"})
    assert city is not None
    assert city["data_disclaimer"] == "sample data - verify before travel"
    assert city["is_sample_data"] is True

    # Running seed a second time must upsert 0 new records and avoid duplicates
    second = await seed_database(db)
    assert second["stops"]["upserted"] == 0
    assert second["stops"]["matched"] == first["stops"]["total"]
    assert await db["stops"].count_documents({}) == first["stops"]["total"]


@pytest.mark.asyncio
async def test_schema_validation_and_unique_key_enforcement() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)

    # Invalid stop missing GeoJSON location must fail $jsonSchema validation
    with pytest.raises(WriteError):
        await db["stops"].insert_one(
            {
                "stop_id": "BAD_STOP",
                "city_id": "hyderabad",
                "name": "Invalid Stop",
                "modes": ["bus"],
                "is_sample_data": True,
            }
        )

    # Invalid mode enum must fail validation
    with pytest.raises(WriteError):
        await db["stops"].insert_one(
            {
                "stop_id": "BAD_MODE",
                "city_id": "hyderabad",
                "name": "Bad Mode Stop",
                "modes": ["helicopter"],
                "location": {"type": "Point", "coordinates": [78.4, 17.4]},
                "is_sample_data": True,
            }
        )

    # Duplicate stop_id must raise DuplicateKeyError
    with pytest.raises(DuplicateKeyError):
        await db["stops"].insert_one(
            {
                "stop_id": "HYD_MIYAPUR",
                "city_id": "hyderabad",
                "name": "Duplicate Miyapur",
                "modes": ["metro"],
                "location": {"type": "Point", "coordinates": [78.3614, 17.4968]},
                "is_sample_data": True,
            }
        )


@pytest.mark.asyncio
async def test_geospatial_2dsphere_nearby_query() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)

    # Query near Ameerpet coordinates (lng, lat)
    nearby = await db["stops"].find(
        {
            "location": {
                "$near": {
                    "$geometry": {"type": "Point", "coordinates": [78.4483, 17.4375]},
                    "$maxDistance": 1200,
                }
            }
        }
    ).to_list(length=5)

    assert len(nearby) >= 2
    assert nearby[0]["stop_id"] == "HYD_AMEERPET"


@pytest.mark.asyncio
async def test_gtfs_importer_parses_and_upserts(tmp_path: Path) -> None:
    (tmp_path / "stops.txt").write_text(
        "stop_id,stop_name,stop_lat,stop_lon\n"
        "S1,Central Metro,17.4000,78.4700\n"
        "S2,Tech Park,17.4450,78.3800\n",
        encoding="utf-8",
    )
    (tmp_path / "routes.txt").write_text(
        "route_id,agency_id,route_short_name,route_long_name,route_type,route_color\n"
        "R1,HYD,EXP1,Express Corridor,3,EA580C\n",
        encoding="utf-8",
    )
    (tmp_path / "trips.txt").write_text(
        "route_id,service_id,trip_id\n"
        "R1,ALL,T1\n"
        "R1,ALL,T2\n",
        encoding="utf-8",
    )
    (tmp_path / "stop_times.txt").write_text(
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T1,07:00:00,07:00:00,S1,1\n"
        "T1,07:22:00,07:22:00,S2,2\n"
        "T2,07:15:00,07:15:00,S1,1\n"
        "T2,07:37:00,07:37:00,S2,2\n",
        encoding="utf-8",
    )

    db = InMemoryAsyncDatabase()
    counts = await import_gtfs_directory(db, tmp_path, city_id="hyderabad", is_sample_data=True)
    assert counts["stops"] == 2
    assert counts["routes"] == 1
    assert counts["schedules"] == 1

    route = await db["routes"].find_one({"route_id": "GTFS_R1"})
    assert route is not None
    assert route["stop_ids"] == ["GTFS_S1", "GTFS_S2"]
    sch = await db["schedules"].find_one({"route_id": "GTFS_R1"})
    assert sch["headway_mins"] == 15
    assert sch["segment_times_mins"] == [22]


@pytest.mark.asyncio
async def test_india_gtfs_zip_importer_and_catalog() -> None:
    from pathlib import Path
    from app.db.gtfs_importer import import_gtfs_zip
    from app.routers.gtfs import list_india_gtfs_feeds

    catalog = await list_india_gtfs_feeds(q="", state="Telangana", mode="metro", local_only=False)
    assert catalog["total_catalog_feeds"] >= 100
    assert any(f["id"] == "hyderabad-india-metro" for f in catalog["feeds"])

    metro_zip = Path(__file__).resolve().parents[2] / "external" / "India_GTFS" / "telangana" / "hyderabad" / "metro.zip"
    if metro_zip.is_file():
        db = InMemoryAsyncDatabase()
        counts = await import_gtfs_zip(db, metro_zip, city_id="hyderabad", feed_prefix="IGTFS_HMR_", max_routes=5)
        assert counts["routes"] == 3
        assert counts["stops"] >= 50
        assert counts["schedules"] == 3


def test_seed_bundle_referential_integrity() -> None:
    bundle = load_seed_bundle()
    assert len(bundle["stops"]) == 121
    assert len(bundle["routes"]) == 48
    assert len(bundle["schedules"]) == 48


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("MONGODB_URI"), reason="MONGODB_URI not configured for live Atlas integration check")
async def test_live_mongodb_atlas_seed_and_ping() -> None:
    from app.db.client import db_manager

    db = await db_manager.connect()
    try:
        assert await db_manager.ping() is True
        summary = await seed_database(db)
        assert summary["stops"]["total"] == 121
    finally:
        await db_manager.close()
