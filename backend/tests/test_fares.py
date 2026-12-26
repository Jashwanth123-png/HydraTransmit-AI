"""Phase 2 tests for deterministic fare calculations from MongoDB fares records."""

from __future__ import annotations

import pytest

from app.db.seed import seed_database
from app.routing.fare_engine import compute_legs_fare
from app.routing.models import LegSegment, StopSummary
from tests.in_memory_db import InMemoryAsyncDatabase


def _stop(sid: str, name: str) -> StopSummary:
    return StopSummary(stop_id=sid, name=name, lat=17.4, lng=78.4)


@pytest.mark.asyncio
async def test_continuous_metro_interchange_charges_single_station_slab() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    fares = await db["fares"].find({"city_id": "hyderabad"}).to_list(length=50)

    # 5 stops on Red + 4 stops on Blue = 9 total Metro hops -> ₹35 slab (NOT ₹25 + ₹15 = ₹40)
    legs = [
        LegSegment(
            leg_index=1,
            mode="metro",
            route_id="R_METRO_RED",
            route_name="Red Line",
            from_stop=_stop("HYD_MIYAPUR", "Miyapur"),
            to_stop=_stop("HYD_AMEERPET", "Ameerpet"),
            stop_count=5,
        ),
        LegSegment(
            leg_index=2,
            mode="metro",
            route_id="R_METRO_BLUE",
            route_name="Blue Line",
            from_stop=_stop("HYD_AMEERPET", "Ameerpet"),
            to_stop=_stop("HYD_RAIDURG", "Raidurg"),
            stop_count=4,
        ),
    ]

    total, used_ids = compute_legs_fare(legs, fares, use_smart_card=False)
    assert total == 35.0
    assert legs[0].fare_inr == 35.0
    assert legs[1].fare_inr == 0.0
    assert "FARE_METRO_STD" in used_ids

    # With 10% Smart Card discount -> round(35 * 0.9) = ₹32
    total_card, _ = compute_legs_fare(legs, fares, use_smart_card=True)
    assert total_card == 32.0


@pytest.mark.asyncio
async def test_pushpak_flat_fare_and_multimodal_sum() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    fares = await db["fares"].find({"city_id": "hyderabad"}).to_list(length=50)

    legs = [
        LegSegment(
            leg_index=1,
            mode="mmts",
            route_id="R_MMTS_FM",
            route_name="MMTS FM",
            from_stop=_stop("HYD_LINGAMPALLY", "Lingampally"),
            to_stop=_stop("HYD_SEC_RLY", "Secunderabad"),
            stop_count=3,
        ),
        LegSegment(
            leg_index=2,
            mode="bus",
            route_id="R_BUS_PUSHPAK_AL",
            route_name="Pushpak AL",
            from_stop=_stop("HYD_SEC_RLY", "Secunderabad"),
            to_stop=_stop("HYD_RGIA_AIRPORT", "RGIA Airport"),
            stop_count=5,
        ),
    ]

    total, used_ids = compute_legs_fare(legs, fares)
    assert legs[0].fare_inr == 5.0
    assert legs[1].fare_inr == 300.0
    assert total == 305.0
    assert set(used_ids) == {"FARE_MMTS_STD", "FARE_BUS_PUSHPAK_AL"}


@pytest.mark.asyncio
async def test_missing_fare_rule_raises_error() -> None:
    legs = [
        LegSegment(
            leg_index=1,
            mode="bus",
            route_id="R_BUS_218D",
            route_name="Bus 218D",
            from_stop=_stop("A", "A"),
            to_stop=_stop("B", "B"),
            stop_count=2,
        )
    ]
    with pytest.raises(ValueError, match="Missing fare rule"):
        compute_legs_fare(legs, [])
