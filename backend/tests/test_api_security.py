"""Phase 3 tests for FastAPI endpoints, query sanitization, rate limiting, and admin auth."""

from __future__ import annotations

import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db.client import get_db
from app.db.seed import seed_database
from app.main import create_app
from app.security.rate_limit import rate_limiter
from app.security.validators import escape_search_regex, validate_anon_uuid
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.fixture
async def api_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-secret-admin-pass")
    get_settings.cache_clear()
    rate_limiter.reset()

    db = InMemoryAsyncDatabase()
    await seed_database(db)

    app = create_app()

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    get_settings.cache_clear()
    rate_limiter.reset()


@pytest.mark.asyncio
async def test_meta_stops_autocomplete_and_nearby(api_client: AsyncClient) -> None:
    meta = await api_client.get("/api/meta")
    assert meta.status_code == 200
    assert meta.json()["stops_count"] == 121
    assert meta.json()["data_disclaimer"] == "sample data - verify before travel"

    # Typo-tolerant autocomplete ("beguluru" -> Bengaluru)
    typo = await api_client.get("/api/stops", params={"q": "beguluru"})
    assert typo.status_code == 200
    assert typo.json()["count"] >= 1
    assert any("Bengaluru" in s["name"] for s in typo.json()["stops"])

    # Autocomplete search with regex special characters must be safely escaped (not crash or match all)
    stops = await api_client.get("/api/stops", params={"q": "Ameerpet"})
    assert stops.status_code == 200
    assert stops.json()["stops"][0]["stop_id"] == "HYD_AMEERPET"

    injected = await api_client.get("/api/stops", params={"q": ".*"})
    assert injected.status_code == 200
    assert injected.json()["count"] == 0

    nearby = await api_client.get("/api/stops/nearby", params={"lat": 17.4375, "lng": 78.4483, "radius_m": 1500})
    assert nearby.status_code == 200
    assert nearby.json()["stops"][0]["stop_id"] == "HYD_AMEERPET"


@pytest.mark.asyncio
async def test_plan_fare_ticketing_and_disruption_endpoints(api_client: AsyncClient) -> None:
    plan_res = await api_client.post(
        "/api/plan",
        json={"from_stop": "Miyapur", "to_stop": "Raidurg"},
    )
    assert plan_res.status_code == 200
    body = plan_res.json()
    assert body["status"] == "ok"
    assert len(body["options"]) >= 2
    assert set(body["picks"].keys()) == {"fastest", "cheapest", "fewest_transfers", "balanced"}

    fare_res = await api_client.post(
        "/api/fare",
        json={"mode": "metro", "stops_count": 9, "use_smart_card": True},
    )
    assert fare_res.status_code == 200
    assert fare_res.json()["base_fare_inr"] == 35.0
    assert fare_res.json()["final_fare_inr"] == 32.0

    tkt_res = await api_client.get("/api/ticketing", params={"mode": "mmts"})
    assert tkt_res.status_code == 200
    assert tkt_res.json()["count"] == 1

    sim_res = await api_client.post(
        "/api/disruptions/simulate",
        json={
            "from_stop": "Raidurg",
            "to_stop": "Begumpet Metro",
            "closed_route_ids": ["R_METRO_BLUE"],
        },
    )
    assert sim_res.status_code == 200
    assert sim_res.json()["impact"]["has_impact"] is True
    for opt in sim_res.json()["disrupted"]["options"]:
        assert "R_METRO_BLUE" not in opt["route_ids_used"]


@pytest.mark.asyncio
async def test_admin_auth_and_rate_limiting(api_client: AsyncClient) -> None:
    # Unauthenticated session check must fail
    no_auth = await api_client.get("/api/admin/session")
    assert no_auth.status_code == 401

    # Wrong password returns 401, then triggers 429 after rate limit (5/min)
    for _ in range(5):
        bad = await api_client.post("/api/admin/login", json={"password": "wrong"})
        assert bad.status_code == 401

    limited = await api_client.post("/api/admin/login", json={"password": "wrong"})
    assert limited.status_code == 429

    # Reset rate limiter and login cleanly
    rate_limiter.reset()
    ok = await api_client.post("/api/admin/login", json={"password": "test-secret-admin-pass"})
    assert ok.status_code == 200
    token = ok.json()["access_token"]

    sess = await api_client.get("/api/admin/session", headers={"Authorization": f"Bearer {token}"})
    assert sess.status_code == 200
    assert sess.json()["authenticated"] is True


def test_security_validators() -> None:
    valid = str(uuid.uuid4())
    assert validate_anon_uuid(valid) == valid

    assert escape_search_regex(".*[$where]") == r"\.\*\[\$where\]"


@pytest.mark.asyncio
async def test_health_and_spa_static_serving(api_client: AsyncClient) -> None:
    health = await api_client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["service"] == "hydratransit-ai"
    assert body["data_disclaimer"] == "sample data - verify before travel"

    root = await api_client.get("/")
    assert root.status_code == 200
    assert "HydraTransit AI" in root.text

    dash = await api_client.get("/api/dashboard")
    assert dash.status_code == 200
    d_json = dash.json()
    assert d_json["network"]["stops_total"] == 121
    assert d_json["network"]["routes_total"] == 48
    assert d_json["eval_summary"]["total_queries"] == 30


@pytest.mark.asyncio
async def test_anywhere_stop_nearby_fallback_and_unknown_message(api_client: AsyncClient) -> None:
    # Even far from a seeded stop with a tight radius, nearby falls back to closest India hub
    far = await api_client.get(
        "/api/stops/nearby",
        params={"lat": 19.0, "lng": 79.5, "radius_m": 500, "limit": 3},
    )
    assert far.status_code == 200
    f_json = far.json()
    assert f_json["snapped_fallback"] is True
    assert f_json["count"] >= 1
    assert "distance_km" in f_json["stops"][0]

    # Coordinate pin planning anywhere in India works end-to-end
    coord_plan = await api_client.post(
        "/api/plan",
        json={"from_stop": "17.445, 78.382", "to_stop": "18.529, 73.874"},
    )
    assert coord_plan.status_code == 200
    cp = coord_plan.json()
    assert cp["status"] == "ok"
    assert len(cp["options"]) >= 1

    # Unknown non-India place gives India-wide message (never Hyderabad-only)
    unk = await api_client.post(
        "/api/plan",
        json={"from_stop": "Miyapur", "to_stop": "Atlantis Underwater City"},
    )
    assert unk.status_code == 200
    msg_en = unk.json()["message"]["en"]
    assert "in Hyderabad transit data" not in msg_en
    assert "India" in msg_en

