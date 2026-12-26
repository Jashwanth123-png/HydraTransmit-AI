"""Tests for commuter user registration with Email OTP verification, login, password hashing, rate limiting, and account isolation."""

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
async def auth_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_SECRET", "test-user-auth-signing-secret")
    monkeypatch.setenv("RATE_LIMIT_USER_AUTH_PER_MIN", "20")
    monkeypatch.setenv("RATE_LIMIT_OTP_PER_MIN", "20")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "test-smtp-pass")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@example.com")
    get_settings.cache_clear()
    rate_limiter.reset()

    sent_otps: dict[str, str] = {}

    async def fake_send_otp(to_email: str, user_name: str, otp_code: str) -> None:
        sent_otps[to_email] = otp_code

    monkeypatch.setattr(user_auth_router, "send_otp_email", fake_send_otp)

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    app = create_app()

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, db, sent_otps

    get_settings.cache_clear()
    rate_limiter.reset()


@pytest.mark.asyncio
async def test_register_login_profile_and_guest_migration(auth_client) -> None:
    client, db, sent_otps = auth_client
    guest_id = str(uuid.uuid4())

    # Guest saves a journey before signing up
    guest_save = await client.post(
        "/api/journeys",
        headers={"X-Anon-Id": guest_id},
        json={
            "from_stop_id": "HYD_MIYAPUR",
            "from_name": "Miyapur",
            "to_stop_id": "HYD_AMEERPET",
            "to_name": "Ameerpet",
            "selected_route": {"option_id": "OPT_1", "total_time_mins": 20, "total_fare_inr": 25},
        },
    )
    assert guest_save.status_code == 201

    # Register user -> creates pending unverified account & dispatches 6-digit OTP
    reg = await client.post(
        "/api/auth/register",
        json={
            "name": "Aarav Reddy",
            "email": "Aarav@Example.com",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
            "preferred_language": "te",
            "migrate_anon_id": guest_id,
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    assert reg_body["requires_verification"] is True
    assert reg_body["email"] == "aarav@example.com"
    otp_code = sent_otps["aarav@example.com"]
    assert len(otp_code) == 6 and otp_code.isdigit()

    # Password & OTP stored in DB must be hashed, never plaintext
    stored = await db["users"].find_one({"email": "aarav@example.com"})
    assert stored is not None
    assert stored["password_hash"] != "StrongPass123"
    assert "$" in stored["password_hash"]
    assert stored["otp_hash"] != otp_code
    assert stored["email_verified"] is False

    # Unverified user cannot log in yet (403)
    blocked_login = await client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "StrongPass123"},
    )
    assert blocked_login.status_code == 403

    # Verify OTP activates account & issues JWT
    verify = await client.post(
        "/api/auth/verify-otp",
        json={"email": "aarav@example.com", "otp": otp_code},
    )
    assert verify.status_code == 200
    ver_body = verify.json()
    assert ver_body["verified"] is True
    assert ver_body["user"]["email_verified"] is True
    assert ver_body["user"]["name"] == "Aarav Reddy"
    token = ver_body["access_token"]

    # OTP cannot be reused
    reuse = await client.post(
        "/api/auth/verify-otp",
        json={"email": "aarav@example.com", "otp": otp_code},
    )
    assert reuse.status_code == 400

    # Duplicate email registration for verified account must return 409
    dup = await client.post(
        "/api/auth/register",
        json={"name": "Clone", "email": "aarav@example.com", "password": "StrongPass123"},
    )
    assert dup.status_code == 409

    # /api/auth/me returns profile
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["user_id"] == ver_body["user"]["user_id"]

    # Migrated guest journey is now accessible under authenticated user token!
    my_journeys = await client.get("/api/journeys", headers={"Authorization": f"Bearer {token}"})
    assert my_journeys.status_code == 200
    assert my_journeys.json()["count"] == 1

    # Wrong password returns 401; valid password returns fresh token
    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    good_login = await client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "StrongPass123"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["name"] == "Aarav Reddy"


@pytest.mark.asyncio
async def test_user_auth_rate_limiting(auth_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _, _ = auth_client
    monkeypatch.setenv("RATE_LIMIT_USER_AUTH_PER_MIN", "3")
    get_settings.cache_clear()
    rate_limiter.reset()

    for _ in range(3):
        r = await client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "secret"})
        assert r.status_code == 401

    limited = await client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "secret"})
    assert limited.status_code == 429
