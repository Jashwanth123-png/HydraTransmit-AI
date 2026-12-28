"""Comprehensive tests for Email OTP Verification, Smart Journey Reminders, and Disruption Alerts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db.client import get_db
from app.db.seed import seed_database
from app.main import create_app
from app.routers import user_auth as user_auth_router
from app.security.rate_limit import rate_limiter
from app.services import automations as automations_service
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.fixture
async def full_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_SECRET", "test-automations-signing-secret")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-secret")
    monkeypatch.setenv("RATE_LIMIT_USER_AUTH_PER_MIN", "30")
    monkeypatch.setenv("RATE_LIMIT_OTP_PER_MIN", "30")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "noreply@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "smtp-pass")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@example.com")
    get_settings.cache_clear()
    rate_limiter.reset()

    captured: dict[str, list[dict]] = {"otp": [], "reminders": [], "disruptions": []}

    async def fake_otp(to_email: str, user_name: str, otp_code: str) -> None:
        captured["otp"].append({"email": to_email, "name": user_name, "otp": otp_code})

    async def fake_reminder(to_email: str, user_name: str, **kwargs) -> None:
        captured["reminders"].append({"email": to_email, **kwargs})

    async def fake_disruption(to_email: str, user_name: str, **kwargs) -> None:
        captured["disruptions"].append({"email": to_email, **kwargs})

    monkeypatch.setattr(user_auth_router, "send_otp_email", fake_otp)
    monkeypatch.setattr(automations_service, "send_journey_reminder_email", fake_reminder)
    monkeypatch.setattr(automations_service, "send_disruption_alert_email", fake_disruption)

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    app = create_app()

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, db, captured

    get_settings.cache_clear()
    rate_limiter.reset()


@pytest.mark.asyncio
async def test_otp_missing_smtp_returns_503_and_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_USERNAME", "")
    monkeypatch.setenv("SMTP_PASSWORD", "")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "")
    monkeypatch.setenv("BREVO_API_KEY", "")
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("AUTH_SECRET", "test-no-smtp-secret")
    get_settings.cache_clear()
    rate_limiter.reset()

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    app = create_app()

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/auth/register",
            json={
                "name": "No SMTP User",
                "email": "nosmtp@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert res.status_code == 503
        assert "SMTP" in res.json()["detail"]
        # Pending unverified record must have been rolled back
        assert await db["users"].find_one({"email": "nosmtp@example.com"}) is None

    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_otp_expiry_attempt_limit_cooldown_and_invalidation(full_client) -> None:
    client, db, captured = full_client

    reg = await client.post(
        "/api/auth/register",
        json={
            "name": "OTP Tester",
            "email": "otp@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert reg.status_code == 201
    first_otp = captured["otp"][-1]["otp"]

    # Immediate resend must hit 60s cooldown (429)
    early_resend = await client.post("/api/auth/resend-otp", json={"email": "otp@example.com"})
    assert early_resend.status_code == 429

    # Backdate last_otp_sent_at beyond cooldown and resend -> invalidates first OTP
    past = (datetime.now(timezone.utc) - timedelta(seconds=90)).isoformat()
    await db["users"].update_one({"email": "otp@example.com"}, {"$set": {"last_otp_sent_at": past}})
    resend = await client.post("/api/auth/resend-otp", json={"email": "otp@example.com"})
    assert resend.status_code == 200
    second_otp = captured["otp"][-1]["otp"]

    # Old OTP no longer works
    if first_otp != second_otp:
        stale = await client.post("/api/auth/verify-otp", json={"email": "otp@example.com", "otp": first_otp})
        assert stale.status_code == 400

    # Expired OTP fails
    expired_time = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    await db["users"].update_one({"email": "otp@example.com"}, {"$set": {"otp_expiry": expired_time}})
    exp_res = await client.post("/api/auth/verify-otp", json={"email": "otp@example.com", "otp": second_otp})
    assert exp_res.status_code == 400
    assert "expired" in exp_res.json()["detail"].lower()

    # Restore valid expiry and test 5 failed attempts lockout
    valid_expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    await db["users"].update_one({"email": "otp@example.com"}, {"$set": {"otp_expiry": valid_expiry, "otp_attempts": 0}})
    wrong_otp = "000000" if second_otp != "000000" else "999999"
    for _ in range(5):
        bad = await client.post("/api/auth/verify-otp", json={"email": "otp@example.com", "otp": wrong_otp})
        assert bad.status_code == 400

    locked = await client.post("/api/auth/verify-otp", json={"email": "otp@example.com", "otp": second_otp})
    assert locked.status_code == 429


@pytest.mark.asyncio
async def test_automation_one_reminders_and_two_disruptions(full_client) -> None:
    client, db, captured = full_client

    # Register & verify commuter
    await client.post(
        "/api/auth/register",
        json={
            "name": "Commuter Priya",
            "email": "priya@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    otp = captured["otp"][-1]["otp"]
    ver = await client.post("/api/auth/verify-otp", json={"email": "priya@example.com", "otp": otp})
    assert ver.status_code == 200
    user_token = ver.json()["access_token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Plan a real DB+Dijkstra journey
    plan = await client.post(
        "/api/plan",
        json={"from_stop": "Miyapur", "to_stop": "Secunderabad Railway Station"},
    )
    assert plan.status_code == 200
    route = plan.json()["options"][0]

    # Save journey with IST departure 2 hours ahead & auto reminders enabled
    dep_dt = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    save = await client.post(
        "/api/journeys",
        headers=user_headers,
        json={
            "from_stop_id": "HYD_MIYAPUR",
            "from_name": "Miyapur",
            "to_stop_id": "HYD_SEC_RLY",
            "to_name": "Secunderabad Railway Station",
            "selected_route": route,
            "departure_at": dep_dt,
            "auto_remind": True,
            "remind_10m_enabled": True,
        },
    )
    assert save.status_code == 201
    scheduled = save.json()["scheduled_reminders"]
    assert len(scheduled) == 2
    assert {r["kind"] for r in scheduled} == {"auto_30m", "auto_10m"}

    # Cancel the 10m reminder and verify it is NOT sent
    rem_10m = next(r for r in scheduled if r["kind"] == "auto_10m")
    rem_30m = next(r for r in scheduled if r["kind"] == "auto_30m")
    cancel_res = await client.patch(
        f"/api/reminders/{rem_10m['reminder_id']}",
        headers=user_headers,
        json={"status": "cancelled"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["reminder"]["status"] == "cancelled"

    # Make both reminders due now
    due_iso = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    await db["reminders"].update_one({"reminder_id": rem_30m["reminder_id"]}, {"$set": {"remind_at": due_iso}})
    await db["reminders"].update_one({"reminder_id": rem_10m["reminder_id"]}, {"$set": {"remind_at": due_iso}})

    first_run = await automations_service.process_due_reminders(db)
    assert first_run["processed"] == 1
    assert first_run["emails_sent"] == 1
    assert len(captured["reminders"]) == 1

    # Re-run must NOT send duplicate reminder
    second_run = await automations_service.process_due_reminders(db)
    assert second_run["processed"] == 0
    assert len(captured["reminders"]) == 1

    # Test Automation Two: Admin creates disruption affecting Red Line Metro
    admin_login = await client.post("/api/admin/login", json={"password": "test-admin-secret"})
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    dis_res = await client.post(
        "/api/admin/disruptions",
        headers=admin_headers,
        json={
            "title": "Red Line Track Inspection",
            "description": "Temporary Red Line suspension between Miyapur and Ameerpet.",
            "source_type": "admin_notice",
            "severity": "high",
            "affected_modes": ["metro"],
            "affected_route_ids": ["R_METRO_RED"],
            "affected_stop_ids": [],
            "expected_impact": "20 min delay",
            "active": True,
        },
    )
    assert dis_res.status_code == 201
    assert dis_res.json()["alert_scan"]["alerts_created"] == 1
    assert len(captured["disruptions"]) == 1

    # Running disruption scan again must NOT create duplicate alerts
    rescan = await automations_service.process_disruption_alerts(db)
    assert rescan["alerts_created"] == 0
    assert len(captured["disruptions"]) == 1

    # Notification Centre reflects both reminder + disruption alert
    notifs = await client.get("/api/notifications", headers=user_headers)
    assert notifs.status_code == 200
    assert notifs.json()["unread_count"] == 2
    types = {n["type"] for n in notifs.json()["notifications"]}
    assert types == {"reminder", "disruption"}

    # Mark one read and delete the other
    items = notifs.json()["notifications"]
    mr = await client.patch(f"/api/notifications/{items[0]['notification_id']}/read", headers=user_headers)
    assert mr.status_code == 200
    assert mr.json()["notification"]["read"] is True

    dl = await client.delete(f"/api/notifications/{items[1]['notification_id']}", headers=user_headers)
    assert dl.status_code == 200

    final_notifs = await client.get("/api/notifications", headers=user_headers)
    assert final_notifs.json()["count"] == 1
    assert final_notifs.json()["unread_count"] == 0

    # Test email_notifications_enabled preference update via PUT /api/auth/me
    upd = await client.put("/api/auth/me", headers=user_headers, json={"email_notifications_enabled": False})
    assert upd.status_code == 200
    assert upd.json()["user"]["email_notifications_enabled"] is False


@pytest.mark.asyncio
async def test_brevo_and_resend_https_email_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from app.services import email_service

    captured_requests: list[dict] = []

    class FakeResponse:
        def __init__(self, status_code: int = 201, text: str = '{"messageId":"abc"}') -> None:
            self.status_code = status_code
            self.text = text

        @property
        def is_success(self) -> bool:
            return 200 <= self.status_code < 300

        def json(self) -> dict:
            return {"messageId": "abc"}

    class FakeAsyncClient:
        def __init__(self, timeout: float = 15.0) -> None:
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url: str, json: dict, headers: dict):
            captured_requests.append({"url": url, "json": json, "headers": headers})
            return FakeResponse(201)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    # Brevo takes priority over SMTP when configured
    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-test-key")
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("EMAIL_FROM", "sender@example.com")
    get_settings.cache_clear()

    assert email_service.is_email_configured() is True
    await email_service.send_otp_email("user@example.com", "Abhi", "123456")
    assert captured_requests[-1]["url"] == email_service.BREVO_API_URL
    assert captured_requests[-1]["headers"]["api-key"] == "xkeysib-test-key"
    assert captured_requests[-1]["json"]["sender"]["email"] == "sender@example.com"
    assert captured_requests[-1]["json"]["to"] == [{"email": "user@example.com"}]
    assert "123456" in captured_requests[-1]["json"]["htmlContent"]

    # Resend works when Brevo is unset
    monkeypatch.setenv("BREVO_API_KEY", "")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    get_settings.cache_clear()

    await email_service.send_otp_email("user2@example.com", "Abhi", "654321")
    assert captured_requests[-1]["url"] == email_service.RESEND_API_URL
    assert captured_requests[-1]["headers"]["Authorization"] == "Bearer re_test_key"
    assert captured_requests[-1]["json"]["to"] == ["user2@example.com"]
    assert "654321" in captured_requests[-1]["json"]["html"]

    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_smtp_errno_101_gives_helpful_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    import smtplib
    from app.services import email_service

    monkeypatch.setenv("BREVO_API_KEY", "")
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@gmail.com")
    get_settings.cache_clear()

    def raise_unreachable(*args, **kwargs):
        raise OSError(101, "Network is unreachable")

    monkeypatch.setattr(smtplib, "SMTP", raise_unreachable)
    with pytest.raises(email_service.EmailDeliveryError) as exc_info:
        await email_service.send_otp_email("user@example.com", "Abhi", "123456")
    assert "BREVO_API_KEY" in str(exc_info.value)

    get_settings.cache_clear()
