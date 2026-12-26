"""Phase 2 tests for deterministic multi-modal routing, curated picks, disruptions, and edge cases."""

from __future__ import annotations

import pytest

from app.db.seed import seed_database
from app.routing.dijkstra import plan_journey
from app.routing.graph import TransitGraph
from app.routing.models import PlannerPreferences
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.fixture
async def seeded_graph() -> TransitGraph:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    return await TransitGraph.load_from_db(db, city_id="hyderabad")


@pytest.mark.asyncio
async def test_multimodal_alternatives_and_all_4_picks(seeded_graph: TransitGraph) -> None:
    # Miyapur -> Secunderabad Railway Station has Metro+Walk, Bus+MMTS, and Bus-only options
    res = plan_journey(seeded_graph, "Miyapur", "Secunderabad Railway Station")

    assert res.status == "ok"
    assert res.data_disclaimer == "sample data - verify before travel"
    assert res.origin is not None and res.origin.stop_id == "HYD_MIYAPUR"
    assert res.destination is not None and res.destination.stop_id == "HYD_SEC_RLY"
    assert len(res.options) >= 2
    assert set(res.picks.keys()) == {"fastest", "cheapest", "fewest_transfers", "balanced"}

    # Fastest option should be faster or equal to cheapest; cheapest should be <= fastest fare
    opt_map = {o.option_id: o for o in res.options}
    fastest = opt_map[res.picks["fastest"].option_id]
    cheapest = opt_map[res.picks["cheapest"].option_id]
    assert fastest.total_time_mins <= cheapest.total_time_mins
    assert cheapest.total_fare_inr <= fastest.total_fare_inr

    # Verify instructions exist in EN, TE, HI and sum of leg fares matches option total_fare_inr
    for opt in res.options:
        assert opt.destination_stop.stop_id == "HYD_SEC_RLY"
        assert pytest.approx(sum(lg.fare_inr for lg in opt.legs), 0.01) == opt.total_fare_inr
        for lg in opt.legs:
            assert lg.instruction_en
            assert lg.instruction_te
            assert lg.instruction_hi


@pytest.mark.asyncio
async def test_telugu_and_hindi_stop_name_resolution(seeded_graph: TransitGraph) -> None:
    # Telugu name query: మియాపూర్ -> చార్మినార్
    res_te = plan_journey(seeded_graph, "మియాపూర్", "చార్మినార్")
    assert res_te.status == "ok"
    assert res_te.origin and res_te.origin.stop_id == "HYD_MIYAPUR"
    assert res_te.destination and res_te.destination.stop_id == "HYD_CHARMINAR"

    # Hindi name query: हाईटेक सिटी -> शमशाबाद एयरपोर्ट
    res_hi = plan_journey(seeded_graph, "हाईटेक सिटी", "शमशाबाद एयरपोर्ट")
    assert res_hi.status == "ok"
    assert res_hi.origin and res_hi.origin.stop_id == "HYD_HITEC_CITY"
    assert res_hi.destination and res_hi.destination.stop_id == "HYD_RGIA_AIRPORT"


@pytest.mark.asyncio
async def test_strict_preference_unavailable_returns_fallback_with_reason(seeded_graph: TransitGraph) -> None:
    # Metro-only from Gachibowli to Charminar is impossible; must fall back with reason
    prefs = PlannerPreferences(allowed_modes=["metro"])
    res = plan_journey(seeded_graph, "Gachibowli Circle", "Charminar", prefs)

    assert res.status == "fallback_ok"
    assert res.preferred_unavailable is True
    assert res.unavailable_reason is not None
    assert "en" in res.unavailable_reason and "te" in res.unavailable_reason and "hi" in res.unavailable_reason
    assert len(res.options) >= 1
    assert res.options[0].matches_preferences is False
    assert any("uses_excluded_mode" in v for v in res.options[0].violated_constraints)


@pytest.mark.asyncio
async def test_budget_constraint_fallback(seeded_graph: TransitGraph) -> None:
    # Airport bus Pushpak costs ₹250+, so max_budget=20 must trigger fallback_ok with budget explanation
    prefs = PlannerPreferences(max_budget=20)
    res = plan_journey(seeded_graph, "Gachibowli Circle", "RGIA Shamshabad Airport", prefs)

    assert res.status == "fallback_ok"
    assert res.preferred_unavailable is True
    assert any("exceeds_budget" in v for v in res.options[0].violated_constraints)


@pytest.mark.asyncio
async def test_disruption_simulator_reroutes_around_closed_line(seeded_graph: TransitGraph) -> None:
    # Normal fastest Raidurg -> Begumpet Metro uses Blue Line
    baseline = plan_journey(seeded_graph, "Raidurg", "Begumpet Metro")
    assert any("R_METRO_BLUE" in opt.route_ids_used for opt in baseline.options)

    # Disrupt Blue Line -> must NOT return R_METRO_BLUE and must flag preferred_unavailable
    disrupted = plan_journey(
        seeded_graph,
        "Raidurg",
        "Begumpet Metro",
        PlannerPreferences(closed_route_ids=["R_METRO_BLUE"]),
    )
    assert disrupted.status == "ok"
    assert disrupted.preferred_unavailable is True
    assert disrupted.unavailable_reason is not None
    for opt in disrupted.options:
        assert "R_METRO_BLUE" not in opt.route_ids_used


@pytest.mark.asyncio
async def test_edge_cases_same_stop_unknown_stop_and_no_route(seeded_graph: TransitGraph) -> None:
    # Same stop
    same = plan_journey(seeded_graph, "Ameerpet", "Ameerpet Interchange")
    assert same.status == "same_stop"
    assert same.options == []

    # Unknown stop
    unknown = plan_journey(seeded_graph, "Narnia Station", "Ameerpet")
    assert unknown.status == "unknown_stop"
    assert unknown.origin is None

    # Isolated destination when all buses are closed (RGIA Airport only has Pushpak buses)
    no_route = plan_journey(
        seeded_graph,
        "Ameerpet",
        "RGIA Shamshabad Airport",
        PlannerPreferences(closed_modes=["bus"]),
    )
    assert no_route.status == "no_route"
    assert no_route.options == []


@pytest.mark.asyncio
async def test_pan_india_intercity_and_typo_resolution() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    india_graph = await TransitGraph.load_from_db(db, city_id="all")

    # Typo "beguluru" -> "hyderabad" works deterministically
    res1 = plan_journey(india_graph, "beguluru", "hyderabad")
    assert res1.status == "ok"
    assert res1.origin and res1.origin.stop_id == "IND_BLR_MAJESTIC"
    assert res1.destination and res1.destination.stop_id == "HYD_SEC_RLY"
    assert len(res1.options) >= 2  # Train vs Bus alternatives

    # Seamless local Hyderabad + Pan-India route: Miyapur -> New Delhi
    res2 = plan_journey(india_graph, "Miyapur", "New Delhi")
    assert res2.status == "ok"
    assert any("train" in opt.modes_used for opt in res2.options)
    assert any("metro" in opt.modes_used for opt in res2.options)


@pytest.mark.asyncio
async def test_anywhere_coordinates_and_expanded_stops() -> None:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    india_graph = await TransitGraph.load_from_db(db, city_id="all")

    # Expanded Hyderabad suburb -> expanded Telangana town
    res_suburb = plan_journey(india_graph, "Kondapur", "Warangal")
    assert res_suburb.status == "ok"
    assert res_suburb.origin and res_suburb.origin.stop_id == "HYD_KONDAPUR"
    assert res_suburb.destination and res_suburb.destination.stop_id == "IND_WGL"
    assert len(res_suburb.options) >= 1

    # Coordinate pin snapping anywhere in India (near HITEC/Kondapur -> near Pune Station)
    res_coord = plan_journey(india_graph, "17.445, 78.382", "18.529, 73.874")
    assert res_coord.status == "ok"
    assert res_coord.origin is not None
    assert res_coord.destination is not None
    assert len(res_coord.options) >= 1

    # Pin format wrapper also resolves cleanly
    res_pin = plan_journey(india_graph, "Pin (25.578, 91.893)", "Guwahati")
    assert res_pin.status == "ok"
    assert res_pin.origin and res_pin.origin.stop_id == "IND_SHL"

