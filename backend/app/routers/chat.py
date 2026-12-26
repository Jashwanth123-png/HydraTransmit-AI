"""Rate-limited conversational AI assistant endpoint with session context & Trust traces."""

from __future__ import annotations

from typing import Any, Literal
from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field

from app.ai.agent import run_chat_turn
from app.config import get_settings
from app.db.client import get_db
from app.security.rate_limit import client_ip, rate_limiter
from app.security.validators import validate_anon_uuid

router = APIRouter(prefix="/api", tags=["chat"])

# Bounded in-memory session context store keyed by (anon_user_id, session_id)
_CHAT_SESSIONS: dict[tuple[str, str], dict[str, Any]] = {}


class ChatTurnInput(BaseModel):
    message: str = Field(..., min_length=1, max_length=600)
    language: Literal["en", "te", "hi"] = "en"
    session_id: str = Field(default="default", min_length=1, max_length=64)
    context_override: dict[str, Any] | None = None


@router.post("/chat")
async def chat_endpoint(
    payload: ChatTurnInput,
    request: Request,
    x_anon_id: str | None = Header(default=None, alias="X-Anon-Id"),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Handle natural-language transit chat with follow-up context and Trust Panel metadata."""
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="chat",
        max_requests=settings.rate_limit_chat_per_min,
        window_seconds=60,
    )

    anon_id = validate_anon_uuid(x_anon_id) if x_anon_id else "anonymous"
    sess_key = (anon_id, payload.session_id.strip())
    session = _CHAT_SESSIONS.setdefault(sess_key, {"history": [], "context": {}})
    if payload.context_override:
        session["context"].update(payload.context_override)

    result = await run_chat_turn(
        db=db,
        message=payload.message,
        preferred_lang=payload.language,
        history=session["history"],
        session_context=session["context"],
    )

    session["context"] = result["session_context"]
    session["history"] = (
        session["history"]
        + [
            {"role": "user", "content": payload.message},
            {"role": "assistant", "content": result["reply"]},
        ]
    )[-10:]

    return result
