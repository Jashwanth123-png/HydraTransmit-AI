"""Password hashing (scrypt) and HMAC-signed session tokens for commuter user accounts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.security.validators import validate_anon_uuid

_user_bearer = HTTPBearer(auto_error=False)
USER_TOKEN_TTL_SECONDS = 7 * 24 * 3600
_EPHEMERAL_FALLBACK_KEY = secrets.token_bytes(32)


def _user_signing_key() -> bytes:
    configured = get_settings().auth_secret.strip()
    if configured:
        return hashlib.sha256(f"hydratransit-user::{configured}".encode("utf-8")).digest()
    return _EPHEMERAL_FALLBACK_KEY


def hash_password(password: str) -> str:
    """Hash user password using per-user random salt and scrypt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"{salt.hex()}${derived.hex()}"


def verify_password(candidate: str, stored_hash: str) -> bool:
    """Verify plaintext password against stored salt$digest in constant time."""
    if "$" not in stored_hash:
        return False
    salt_hex, digest_hex = stored_hash.split("$", 1)
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    actual = hashlib.scrypt(candidate.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return hmac.compare_digest(actual, expected)


def create_user_token(user_id: str, email: str, name: str) -> tuple[str, int]:
    """Issue a signed HMAC-SHA256 bearer token for a logged-in user."""
    exp = int(time.time()) + USER_TOKEN_TTL_SECONDS
    payload = json.dumps(
        {"role": "user", "sub": user_id, "email": email, "name": name, "exp": exp},
        separators=(",", ":"),
    ).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_user_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}", exp


def verify_user_token(token: str) -> dict:
    """Validate signature and expiry of a user bearer token."""
    if "." not in token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user session token.")
    payload_b64, sig = token.split(".", 1)
    expected_sig = hmac.new(_user_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user session token.")

    padding = "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed user session token.") from exc

    if payload.get("role") != "user" or int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User session expired.")
    return payload


async def require_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_user_bearer),
) -> dict:
    """FastAPI dependency requiring an authenticated commuter account."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return verify_user_token(creds.credentials)


async def get_effective_owner_id(
    creds: HTTPAuthorizationCredentials | None = Depends(_user_bearer),
    x_anon_id: str | None = Header(default=None, alias="X-Anon-Id"),
) -> str:
    """Resolve authenticated user_id when signed in, else validated guest X-Anon-Id UUIDv4."""
    if creds is not None:
        if creds.scheme.lower() != "bearer":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authorization scheme.")
        payload = verify_user_token(creds.credentials)
        return str(payload["sub"])
    return validate_anon_uuid(x_anon_id)
