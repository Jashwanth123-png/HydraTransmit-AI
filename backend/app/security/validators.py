"""Strict input validators preventing MongoDB query injection and bad IDs."""

from __future__ import annotations

import re
import uuid
from fastapi import Header, HTTPException, status

SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{2,64}$")


def validate_safe_id(value: str, field_name: str = "id") -> str:
    """Ensure identifier strings contain only safe alphanumeric/dash/underscore characters."""
    cleaned = value.strip()
    if not SAFE_ID_PATTERN.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name} format.",
        )
    return cleaned


def validate_anon_uuid(anon_id: str | None) -> str:
    """Validate anonymous browser UUIDv4 header without requiring user login."""
    if not anon_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-Anon-Id anonymous browser UUID header.",
        )
    try:
        parsed = uuid.UUID(anon_id.strip(), version=4)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Anon-Id format; expected UUIDv4.",
        ) from exc
    return str(parsed)


async def get_anon_user_id(x_anon_id: str | None = Header(default=None, alias="X-Anon-Id")) -> str:
    """FastAPI dependency returning validated UUIDv4 anonymous browser ID."""
    return validate_anon_uuid(x_anon_id)


def escape_search_regex(raw_query: str) -> str:
    """Escape raw user text before using in a safe MongoDB $regex search."""
    cleaned = raw_query.strip()[:80]
    return re.escape(cleaned)
