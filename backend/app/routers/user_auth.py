"""Commuter user registration, email OTP verification, login, and profile endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import re
import secrets
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.db.client import get_db
from app.security.rate_limit import client_ip, rate_limiter
from app.security.user_auth import (
    _user_signing_key,
    create_user_token,
    hash_password,
    require_user,
    verify_password,
)
from app.security.validators import validate_anon_uuid
from app.services.email_service import (
    EmailConfigError,
    EmailDeliveryError,
    is_smtp_configured,
    send_otp_email,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["user_auth"])

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
OTP_EXPIRY_MINUTES = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5
UNVERIFIED_CLEANUP_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _parse_iso(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if not EMAIL_REGEX.match(cleaned) or len(cleaned) > 160:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Please enter a valid email address.")
    return cleaned


def _generate_otp() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def _hash_otp(email: str, otp: str) -> str:
    secret = _user_signing_key()
    msg = f"otp:{email.strip().lower()}:{otp.strip()}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def _verify_otp_hash(email: str, otp: str, expected_hash: str | None) -> bool:
    if not expected_hash:
        return False
    candidate = _hash_otp(email, otp)
    return hmac.compare_digest(candidate, expected_hash)


async def cleanup_expired_unverified_accounts(db) -> int:
    """Remove unverified accounts older than UNVERIFIED_CLEANUP_HOURS."""
    cutoff = (_now() - timedelta(hours=UNVERIFIED_CLEANUP_HOURS)).isoformat()
    result = await db["users"].delete_many(
        {"email_verified": False, "created_at": {"$lte": cutoff}}
    )
    return int(getattr(result, "deleted_count", 0))


def _serialize_user(user_doc: dict) -> dict:
    return {
        "user_id": user_doc["user_id"],
        "name": user_doc["name"],
        "email": user_doc["email"],
        "preferred_language": user_doc.get("preferred_language", "en"),
        "email_verified": bool(user_doc.get("email_verified", True)),
        "email_notifications_enabled": bool(user_doc.get("email_notifications_enabled", True)),
        "created_at": user_doc["created_at"],
    }


async def _migrate_guest_records(db, migrate_anon_id: str | None, user_id: str) -> None:
    if not migrate_anon_id:
        return
    guest_id = validate_anon_uuid(migrate_anon_id)
    for coll in ("journeys", "checklists", "reminders"):
        docs = await db[coll].find({"anon_user_id": guest_id}).to_list(length=100)
        for doc in docs:
            key_field = {"journeys": "journey_id", "checklists": "checklist_id", "reminders": "reminder_id"}[coll]
            await db[coll].update_one({key_field: doc[key_field]}, {"$set": {"anon_user_id": user_id}})


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str | None = Field(default=None, min_length=6, max_length=128)
    preferred_language: Literal["en", "te", "hi"] = "en"
    migrate_anon_id: str | None = None


class EmailOnlyRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)


class VerifyOtpRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    migrate_anon_id: str | None = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_user(payload: RegisterRequest, request: Request, db=Depends(get_db)) -> dict:
    """Create a pending unverified commuter account and email a 6-digit verification OTP."""
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="user_auth",
        max_requests=settings.rate_limit_user_auth_per_min,
        window_seconds=60,
    )

    if payload.confirm_password is not None and payload.password != payload.confirm_password:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Passwords do not match.")

    email = _normalize_email(payload.email)
    await cleanup_expired_unverified_accounts(db)

    existing = await db["users"].find_one({"email": email}, {"_id": 0})
    if existing is not None:
        if existing.get("email_verified", True):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
        # Unverified account exists: allow re-registration only after removing stale unverified entry
        await db["users"].delete_one({"user_id": existing["user_id"]})

    otp = _generate_otp()
    now_dt = _now()
    now = now_dt.isoformat()
    expiry = (now_dt + timedelta(minutes=OTP_EXPIRY_MINUTES)).isoformat()

    user_id = f"USR_{uuid.uuid4().hex[:12]}"
    user_doc = {
        "user_id": user_id,
        "email": email,
        "name": payload.name.strip(),
        "password_hash": hash_password(payload.password),
        "preferred_language": payload.preferred_language,
        "email_verified": False,
        "email_notifications_enabled": True,
        "otp_hash": _hash_otp(email, otp),
        "otp_expiry": expiry,
        "otp_attempts": 0,
        "last_otp_sent_at": now,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db["users"].insert_one(user_doc)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.") from exc

    try:
        await send_otp_email(email, user_doc["name"], otp)
    except EmailConfigError as exc:
        await db["users"].delete_one({"user_id": user_id})
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except EmailDeliveryError as exc:
        await db["users"].delete_one({"user_id": user_id})
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    if payload.migrate_anon_id:
        await _migrate_guest_records(db, payload.migrate_anon_id, user_id)

    return {
        "requires_verification": True,
        "email": email,
        "expires_in_seconds": OTP_EXPIRY_MINUTES * 60,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "message": "Verification OTP sent to your email. Please enter the 6-digit code within 5 minutes.",
    }


async def _issue_and_send_otp(email_raw: str, request: Request, db) -> dict:
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="otp_send",
        max_requests=settings.rate_limit_otp_per_min,
        window_seconds=60,
    )

    if not is_smtp_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email service is not configured. Please set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL in .env.",
        )

    email = _normalize_email(email_raw)
    user_doc = await db["users"].find_one({"email": email}, {"_id": 0})
    generic_ok = {
        "sent": True,
        "email": email,
        "expires_in_seconds": OTP_EXPIRY_MINUTES * 60,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "message": "If an unverified account exists for this email, a new 6-digit OTP has been sent.",
    }
    if user_doc is None or user_doc.get("email_verified", True):
        return generic_ok

    now_dt = _now()
    last_sent = _parse_iso(user_doc.get("last_otp_sent_at"))
    if last_sent is not None:
        elapsed = (now_dt - last_sent).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            wait_secs = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_secs} seconds before requesting another OTP.",
            )

    otp = _generate_otp()
    now = now_dt.isoformat()
    expiry = (now_dt + timedelta(minutes=OTP_EXPIRY_MINUTES)).isoformat()
    await db["users"].update_one(
        {"user_id": user_doc["user_id"]},
        {
            "$set": {
                "otp_hash": _hash_otp(email, otp),
                "otp_expiry": expiry,
                "otp_attempts": 0,
                "last_otp_sent_at": now,
                "updated_at": now,
            }
        },
    )

    try:
        await send_otp_email(email, user_doc["name"], otp)
    except EmailConfigError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return generic_ok


@router.post("/send-otp")
async def send_otp(payload: EmailOnlyRequest, request: Request, db=Depends(get_db)) -> dict:
    """Send a fresh 6-digit verification OTP to an unverified account."""
    return await _issue_and_send_otp(payload.email, request, db)


@router.post("/resend-otp")
async def resend_otp(payload: EmailOnlyRequest, request: Request, db=Depends(get_db)) -> dict:
    """Resend a fresh 6-digit verification OTP after the 60-second cooldown."""
    return await _issue_and_send_otp(payload.email, request, db)


@router.post("/verify-otp")
async def verify_otp(payload: VerifyOtpRequest, request: Request, db=Depends(get_db)) -> dict:
    """Verify 6-digit OTP, activate account, and issue a commuter JWT."""
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="otp_verify",
        max_requests=settings.rate_limit_otp_per_min * 2,
        window_seconds=60,
    )

    email = _normalize_email(payload.email)
    user_doc = await db["users"].find_one({"email": email}, {"_id": 0})
    if user_doc is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code.")

    if user_doc.get("email_verified", False):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is already verified. Please sign in.")

    attempts = int(user_doc.get("otp_attempts", 0))
    if attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect OTP attempts. Please request a new OTP.",
        )

    expiry_dt = _parse_iso(user_doc.get("otp_expiry"))
    if expiry_dt is None or _now() > expiry_dt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This OTP has expired. Please request a new verification code.",
        )

    if not _verify_otp_hash(email, payload.otp, user_doc.get("otp_hash")):
        new_attempts = attempts + 1
        await db["users"].update_one(
            {"user_id": user_doc["user_id"]},
            {"$set": {"otp_attempts": new_attempts, "updated_at": _now_iso()}},
        )
        remaining = max(0, OTP_MAX_ATTEMPTS - new_attempts)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Incorrect OTP. {remaining} attempt(s) remaining." if remaining > 0 else "Too many incorrect OTP attempts. Please request a new OTP.",
        )

    now = _now_iso()
    await db["users"].update_one(
        {"user_id": user_doc["user_id"]},
        {
            "$set": {
                "email_verified": True,
                "otp_hash": None,
                "otp_expiry": None,
                "otp_attempts": 0,
                "updated_at": now,
            }
        },
    )

    if payload.migrate_anon_id:
        await _migrate_guest_records(db, payload.migrate_anon_id, user_doc["user_id"])

    updated = await db["users"].find_one({"user_id": user_doc["user_id"]}, {"_id": 0, "password_hash": 0, "otp_hash": 0})
    assert updated is not None
    token, expires_at = create_user_token(
        user_id=updated["user_id"],
        email=updated["email"],
        name=updated["name"],
    )
    return {
        "verified": True,
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": _serialize_user(updated),
    }


@router.post("/login")
async def login_user(payload: LoginRequest, request: Request, db=Depends(get_db)) -> dict:
    """Authenticate verified commuter account against MongoDB password hash."""
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="user_auth",
        max_requests=settings.rate_limit_user_auth_per_min,
        window_seconds=60,
    )

    email = _normalize_email(payload.email)
    user_doc = await db["users"].find_one({"email": email}, {"_id": 0})
    if user_doc is None or not verify_password(payload.password, user_doc["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if user_doc.get("email_verified") is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified. Please verify your account with the 6-digit OTP sent to your email.",
        )

    token, expires_at = create_user_token(
        user_id=user_doc["user_id"],
        email=user_doc["email"],
        name=user_doc["name"],
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": _serialize_user(user_doc),
    }


class UpdateProfileRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    email: str | None = Field(default=None, min_length=5, max_length=160)
    preferred_language: Literal["en", "te", "hi"] | None = None
    email_notifications_enabled: bool | None = None
    current_password: str | None = Field(default=None, min_length=1, max_length=128)
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


@router.get("/me")
async def get_profile(payload: dict = Depends(require_user), db=Depends(get_db)) -> dict:
    """Return current authenticated user's profile."""
    user_doc = await db["users"].find_one(
        {"user_id": payload["sub"]},
        {"_id": 0, "password_hash": 0, "otp_hash": 0},
    )
    if user_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {"user": _serialize_user(user_doc)}


@router.put("/me")
async def update_profile(
    body: UpdateProfileRequest,
    payload: dict = Depends(require_user),
    db=Depends(get_db),
) -> dict:
    """Update the authenticated user's name, email, language, notifications, or password."""
    user_id = payload["sub"]
    user_doc = await db["users"].find_one({"user_id": user_id}, {"_id": 0})
    if user_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    updates: dict = {"updated_at": _now_iso()}
    if body.name is not None:
        cleaned_name = body.name.strip()
        if len(cleaned_name) < 2:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Name must be at least 2 characters.")
        updates["name"] = cleaned_name

    if body.email is not None:
        new_email = _normalize_email(body.email)
        if new_email != user_doc["email"]:
            existing = await db["users"].find_one({"email": new_email}, {"_id": 1, "user_id": 1})
            if existing is not None and existing.get("user_id") != user_id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This email is already in use.")
            updates["email"] = new_email

    if body.preferred_language is not None:
        updates["preferred_language"] = body.preferred_language

    if body.email_notifications_enabled is not None:
        updates["email_notifications_enabled"] = body.email_notifications_enabled

    if body.new_password:
        if not body.current_password or not verify_password(body.current_password, user_doc["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")
        updates["password_hash"] = hash_password(body.new_password)

    await db["users"].update_one({"user_id": user_id}, {"$set": updates})
    updated = await db["users"].find_one({"user_id": user_id}, {"_id": 0, "password_hash": 0, "otp_hash": 0})
    assert updated is not None
    token, expires_at = create_user_token(
        user_id=user_id,
        email=updated["email"],
        name=updated["name"],
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": _serialize_user(updated),
    }
