"""Phase 6 tests for anonymous user history, checklists, reminders, feedback, and Admin CRUD."""

from __future__ import annotations

import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db.client import get_db
from app.db.seed import seed_database
from app.main import create_app
from app.routers import user_auth as user_auth_router
from app.security.rate_limit import rate_limiter
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.fixture
async def phase6_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "phase6-admin-pass")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "smtp-pass")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@example.com")
    get_settings.cache_clear()
    rate_limiter.reset()

    sent_otps: dict[str, str] = {}

    async def fake_otp(to_email: str, user_name: str, otp_code: str) -> None:
        sent_otps[to_email] = otp_code

    monkeypatch.setattr(user_auth_router, "send_otp_email", fake_otp)

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    app = create_app()
    app.state.sent_otps = sent_otps

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, db

    get_settings.cache_clear()
    rate_limiter.reset()


@pytest.mark.asyncio
async def test_user_history_checklist_reminders_and_feedback_isolation(phase6_client) -> None:
    client, _ = phase6_client
    user_a = {"X-Anon-Id": str(uuid.uuid4())}
    user_b = {"X-Anon-Id": str(uuid.uuid4())}

    # Missing or invalid X-Anon-Id must be rejected
    bad = await client.get("/api/journeys")
    assert bad.status_code == 400
    bad_fmt = await client.get("/api/journeys", headers={"X-Anon-Id": "not-a-uuid"})
    assert bad_fmt.status_code == 400

    # Save journey for User A
    saved = await client.post(
        "/api/journeys",
        headers=user_a,
        json={
            "from_stop_id": "HYD_MIYAPUR",
            "from_name": "Miyapur",
            "to_stop_id": "HYD_AMEERPET",
            "to_name": "Ameerpet",
            "selected_route": {"option_id": "OPT_1", "total_time_mins": 20, "total_fare_inr": 25},
        },
    )
    assert saved.status_code == 201
    jid = saved.json()["journey"]["journey_id"]

    # User A sees it; User B cannot view or delete it
    assert (await client.get("/api/journeys", headers=user_a)).json()["count"] == 1
    assert (await client.get("/api/journeys", headers=user_b)).json()["count"] == 0
    assert (await client.delete(f"/api/journeys/{jid}", headers=user_b)).status_code == 404

    # Checklist create -> update -> delete
    chk = await client.post(
        "/api/checklists",
        headers=user_a,
        json={"title": "Metro Trip", "items": [{"text": "Top up Smart Card", "done": False}]},
    )
    assert chk.status_code == 201
    cid = chk.json()["checklist"]["checklist_id"]
    upd = await client.patch(
        f"/api/checklists/{cid}",
        headers=user_a,
        json={"items": [{"text": "Top up Smart Card", "done": True}]},
    )
    assert upd.status_code == 200
    assert upd.json()["checklist"]["items"][0]["done"] is True

    # Reminder create -> mark done -> delete
    rem = await client.post(
        "/api/reminders",
        headers=user_a,
        json={"title": "Leave for Miyapur Metro", "remind_at": "2026-12-24T08:30"},
    )
    assert rem.status_code == 201
    rid = rem.json()["reminder"]["reminder_id"]
    rem_upd = await client.patch(f"/api/reminders/{rid}", headers=user_a, json={"completed": True})
    assert rem_upd.status_code == 200 and rem_upd.json()["reminder"]["completed"] is True

    # Feedback submit
    fb = await client.post(
        "/api/feedback",
        headers=user_a,
        json={"target_type": "route", "target_id": "R_METRO_RED", "rating": 5, "comment": "Accurate times!"},
    )
    assert fb.status_code == 201
    assert (await client.get("/api/feedback/mine", headers=user_a)).json()["count"] == 1

    # Delete journey cleanly
    assert (await client.delete(f"/api/journeys/{jid}", headers=user_a)).status_code == 200


@pytest.mark.asyncio
async def test_admin_crud_stops_routes_fares_and_feedback(phase6_client) -> None:
    client, _ = phase6_client

    # Unauthorized requests blocked
    assert (await client.get("/api/admin/overview")).status_code == 401

    login = await client.post("/api/admin/login", json={"password": "phase6-admin-pass"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ov = await client.get("/api/admin/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["counts"]["stops"] == 121

    # Create a custom stop via admin
    stop_res = await client.post(
        "/api/admin/stops",
        headers=headers,
        json={
            "stop_id": "HYD_TEST_HUB",
            "name": "Test Hub",
            "modes": ["bus"],
            "lat": 17.42,
            "lng": 78.45,
            "landmark": "Near Test Square",
        },
    )
    assert stop_res.status_code == 201
    assert (await client.delete("/api/admin/stops/HYD_TEST_HUB", headers=headers)).status_code == 200

    # Toggle route active state and restore it
    tog = await client.patch("/api/admin/routes/R_METRO_GREEN/toggle", headers=headers)
    assert tog.status_code == 200 and tog.json()["route"]["active"] is False
    tog2 = await client.patch("/api/admin/routes/R_METRO_GREEN/toggle", headers=headers)
    assert tog2.status_code == 200 and tog2.json()["route"]["active"] is True

    # Create and delete custom route with auto-schedule
    new_r = await client.post(
        "/api/admin/routes",
        headers=headers,
        json={
            "route_id": "R_ADMIN_TEST",
            "city_id": "hyderabad",
            "name": "Admin Express Test",
            "mode": "bus",
            "line_code": "ADM1",
            "stop_ids": ["HYD_MIYAPUR", "HYD_AMEERPET"],
            "headway_mins": 10,
        },
    )
    assert new_r.status_code == 201
    assert new_r.json()["schedule"]["schedule_id"] == "SCH_R_ADMIN_TEST"
    del_r = await client.delete("/api/admin/routes/R_ADMIN_TEST", headers=headers)
    assert del_r.status_code == 200

    # Update fare notes
    fares = (await client.get("/api/admin/fares", headers=headers)).json()["fares"]
    f0 = fares[0]
    f_upd = await client.put(
        f"/api/admin/fares/{f0['fare_id']}",
        headers=headers,
        json={
            "slabs": f0["slabs"],
            "smart_card_discount_pct": f0.get("smart_card_discount_pct", 0),
            "notes": "Updated via admin test",
        },
    )
    assert f_upd.status_code == 200
    assert f_upd.json()["fare"]["notes"] == "Updated via admin test"

    # Submit feedback and moderate via admin
    anon = {"X-Anon-Id": str(uuid.uuid4())}
    fb = await client.post(
        "/api/feedback",
        headers=anon,
        json={"target_type": "app", "rating": 4, "comment": "Great map colors"},
    )
    fb_id = fb.json()["feedback"]["feedback_id"]
    mod = await client.patch(
        f"/api/admin/feedback/{fb_id}",
        headers=headers,
        json={"status": "resolved"},
    )
    assert mod.status_code == 200 and mod.json()["feedback"]["status"] == "resolved"


@pytest.mark.asyncio
async def test_admin_signup_profile_update_and_user_management(phase6_client) -> None:
    client, _ = phase6_client

    # Register a commuter user and verify OTP
    reg = await client.post(
        "/api/auth/register",
        json={
            "name": "Original User",
            "email": "origuser@example.com",
            "password": "UserPass123",
            "confirm_password": "UserPass123",
            "preferred_language": "en",
        },
    )
    assert reg.status_code == 201
    otp = client._transport.app.state.sent_otps["origuser@example.com"]
    ver = await client.post(
        "/api/auth/verify-otp",
        json={"email": "origuser@example.com", "otp": otp},
    )
    assert ver.status_code == 200
    user_token = ver.json()["access_token"]
    user_id = ver.json()["user"]["user_id"]

    # User updates their own profile (name, language, password)
    upd_me = await client.put(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "name": "Updated Commuter",
            "preferred_language": "te",
            "current_password": "UserPass123",
            "new_password": "NewUserPass456",
        },
    )
    assert upd_me.status_code == 200
    assert upd_me.json()["user"]["name"] == "Updated Commuter"
    assert upd_me.json()["user"]["preferred_language"] == "te"

    # Admin signup is disabled (only a single admin exists)
    no_signup = await client.post(
        "/api/admin/signup",
        json={
            "name": "Second Admin",
            "username": "secondadmin",
            "email": "second@example.com",
            "password": "AdminPass123",
            "setup_key": "phase6-admin-pass",
        },
    )
    assert no_signup.status_code in {404, 405}

    # Single seeded admin logs in with username "admin"
    adm_login = await client.post(
        "/api/admin/login",
        json={"username": "admin", "password": "phase6-admin-pass"},
    )
    assert adm_login.status_code == 200
    admin_token = adm_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Single admin edits its own profile details
    upd_adm = await client.put(
        "/api/admin/profile",
        headers=admin_headers,
        json={
            "name": "Lead System Admin",
            "current_password": "phase6-admin-pass",
            "new_password": "NewAdminPass456",
        },
    )
    assert upd_adm.status_code == 200
    assert upd_adm.json()["admin"]["name"] == "Lead System Admin"

    # Admin logs in with new password
    adm_relogin = await client.post(
        "/api/admin/login",
        json={"username": "admin", "password": "NewAdminPass456"},
    )
    assert adm_relogin.status_code == 200

    # Admin lists and edits commuter user details
    users_res = await client.get("/api/admin/users", headers=admin_headers)
    assert users_res.status_code == 200
    assert any(u["user_id"] == user_id for u in users_res.json()["users"])

    adm_upd_user = await client.put(
        f"/api/admin/users/{user_id}",
        headers=admin_headers,
        json={"name": "Admin Renamed User", "preferred_language": "hi"},
    )
    assert adm_upd_user.status_code == 200
    assert adm_upd_user.json()["user"]["name"] == "Admin Renamed User"
    assert adm_upd_user.json()["user"]["preferred_language"] == "hi"
