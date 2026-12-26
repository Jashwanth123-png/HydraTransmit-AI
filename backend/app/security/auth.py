"""HMAC-signed bearer token authentication for the password-protected Admin Portal."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

_bearer_scheme = HTTPBearer(auto_error=False)
TOKEN_TTL_SECONDS = 8 * 3600


def _signing_key(admin_password: str) -> bytes:
    return hashlib.sha256(f"hydratransit-admin::{admin_password}".encode("utf-8")).digest()


def verify_admin_password(candidate: str) -> bool:
    """Verify password against ADMIN_PASSWORD env var using constant-time comparison."""
    expected = get_settings().admin_password
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_PASSWORD is not configured on the server.",
        )
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def create_admin_token(admin_id: str = "env_admin", email: str = "", name: str = "Admin") -> tuple[str, int]:
    """Create a short-lived HMAC-SHA256 signed admin session token."""
    expected = get_settings().admin_password
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_PASSWORD is not configured on the server.",
        )
    exp = int(time.time()) + TOKEN_TTL_SECONDS
    payload = json.dumps(
        {"role": "admin", "sub": admin_id, "email": email, "name": name, "exp": exp},
        separators=(",", ":"),
    ).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_signing_key(expected), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}", exp


def verify_admin_token(token: str) -> dict:
    """Validate HMAC signature and expiration on an admin bearer token."""
    expected = get_settings().admin_password
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_PASSWORD is not configured on the server.",
        )
    if "." not in token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token.")
    payload_b64, sig = token.split(".", 1)
    expected_sig = hmac.new(_signing_key(expected), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token.")

    padding = "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed admin token.") from exc

    if payload.get("role") != "admin" or int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin session expired.")
    return payload


async def require_admin(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict:
    """FastAPI dependency protecting all admin endpoints."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin bearer token required.",
        )
    return verify_admin_token(creds.credentials)
