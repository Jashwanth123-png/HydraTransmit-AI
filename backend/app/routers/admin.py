"""Rate-limited Admin authentication and protected CRUD endpoints for stops, routes, fares, and feedback."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db.client import get_db
from app.db.schemas import REQUIRED_COLLECTIONS
from app.db.seed import seed_database
from app.routing.graph import invalidate_graph_cache
from app.routing.models import TransitMode
from app.security.auth import create_admin_token, require_admin, verify_admin_password
from app.security.rate_limit import client_ip, rate_limiter
from app.security.user_auth import hash_password, verify_password
from app.security.validators import validate_safe_id
from app.services.automations import process_disruption_alerts, process_due_reminders

router = APIRouter(prefix="/api/admin", tags=["admin"])
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if not EMAIL_REGEX.match(cleaned) or len(cleaned) > 160:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Please enter a valid email address.")
    return cleaned


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AdminLoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=160)
    username: str | None = Field(default=None, max_length=64)


class AdminProfileUpdateInput(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    username: str | None = Field(default=None, min_length=2, max_length=40)
    email: str | None = Field(default=None, min_length=5, max_length=160)
    current_password: str | None = Field(default=None, min_length=1, max_length=128)
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


class AdminUserUpdateInput(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    email: str | None = Field(default=None, min_length=5, max_length=160)
    preferred_language: Literal["en", "te", "hi"] | None = None
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


class AdminStopInput(BaseModel):
    stop_id: str = Field(..., min_length=2, max_length=64)
    city_id: str = Field(default="hyderabad", min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=120)
    name_te: str = Field(default="", max_length=120)
    name_hi: str = Field(default="", max_length=120)
    aliases: list[str] = Field(default_factory=list)
    modes: list[TransitMode] = Field(..., min_length=1)
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    zone: str = Field(default="Central", max_length=40)
    landmark: str = Field(default="", max_length=160)
    is_interchange: bool = False
    accessible: bool = True


class AdminRouteInput(BaseModel):
    route_id: str = Field(..., min_length=2, max_length=64)
    city_id: str = Field(default="hyderabad", min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=140)
    name_te: str = Field(default="", max_length=140)
    name_hi: str = Field(default="", max_length=140)
    mode: TransitMode
    line_code: str = Field(..., min_length=1, max_length=32)
    operator: str = Field(default="HydraTransit Operator", max_length=80)
    color: str = Field(default="#2563EB", max_length=20)
    stop_ids: list[str] = Field(..., min_length=2)
    bidirectional: bool = True
    active: bool = True
    notes: str = Field(default="", max_length=250)
    headway_mins: int = Field(default=15, ge=1, le=360)
    segment_times_mins: list[int] | None = None


class FareSlabInput(BaseModel):
    min_units: int = Field(..., ge=0)
    max_units: int = Field(..., ge=0)
    fare: float = Field(..., ge=0)


class AdminFareUpdateInput(BaseModel):
    slabs: list[FareSlabInput] = Field(..., min_length=1)
    smart_card_discount_pct: float = Field(default=0, ge=0, le=100)
    notes: str = Field(default="", max_length=250)


class AdminFeedbackStatusInput(BaseModel):
    status: Literal["open", "reviewed", "resolved"]


@router.post("/login")
async def admin_login(payload: AdminLoginRequest, request: Request, db=Depends(get_db)) -> dict:
    """Authenticate admin via MongoDB admin account (username/email+password) or ADMIN_PASSWORD env var."""
    settings = get_settings()
    rate_limiter.check(
        key=client_ip(request),
        bucket="admin_login",
        max_requests=settings.rate_limit_login_per_min,
        window_seconds=60,
    )
    identifier = (payload.username or payload.email or "").strip().lower()
    if identifier:
        if "@" in identifier:
            email = _normalize_email(identifier)
            admin_doc = await db["admins"].find_one({"email": email}, {"_id": 0})
        else:
            admin_doc = await db["admins"].find_one({"username": identifier}, {"_id": 0})
        if admin_doc is None or not verify_password(payload.password, admin_doc["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid admin username/email or password.",
            )
        token, expires_at = create_admin_token(
            admin_id=admin_doc["admin_id"],
            email=admin_doc["email"],
            name=admin_doc["name"],
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_at": expires_at,
            "admin": {
                "admin_id": admin_doc["admin_id"],
                "name": admin_doc["name"],
                "username": admin_doc.get("username", ""),
                "email": admin_doc["email"],
                "created_at": admin_doc.get("created_at", ""),
                "is_env_admin": False,
            },
        }

    if not verify_admin_password(payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin password.",
        )
    token, expires_at = create_admin_token(admin_id="env_admin", email="", name="Master Admin")
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "admin": {
            "admin_id": "env_admin",
            "name": "Master Admin",
            "email": "",
            "is_env_admin": True,
        },
    }


@router.get("/session")
async def admin_session(admin_payload: dict = Depends(require_admin)) -> dict:
    return {
        "authenticated": True,
        "role": admin_payload["role"],
        "admin_id": admin_payload.get("sub", "env_admin"),
        "name": admin_payload.get("name", "Master Admin"),
        "email": admin_payload.get("email", ""),
        "exp": admin_payload["exp"],
    }


@router.get("/profile")
async def admin_get_profile(admin_payload: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    admin_id = admin_payload.get("sub", "env_admin")
    if admin_id == "env_admin":
        return {
            "admin": {
                "admin_id": "env_admin",
                "name": "Master Admin",
                "email": "",
                "is_env_admin": True,
            }
        }
    doc = await db["admins"].find_one({"admin_id": admin_id}, {"_id": 0, "password_hash": 0})
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admin account not found.")
    doc["is_env_admin"] = False
    return {"admin": doc}


@router.put("/profile")
async def admin_update_profile(
    body: AdminProfileUpdateInput,
    admin_payload: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    admin_id = admin_payload.get("sub", "env_admin")
    if admin_id == "env_admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Master env admin is managed via ADMIN_PASSWORD. Create an admin account via Admin Sign Up to edit profile details.",
        )
    doc = await db["admins"].find_one({"admin_id": admin_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admin account not found.")

    updates: dict[str, Any] = {"updated_at": _now_iso()}
    if body.name is not None:
        updates["name"] = body.name.strip()
    if body.username is not None:
        new_username = body.username.strip().lower()
        if new_username != doc.get("username"):
            dup_u = await db["admins"].find_one({"username": new_username}, {"_id": 1, "admin_id": 1})
            if dup_u is not None and dup_u.get("admin_id") != admin_id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Admin username is already in use.")
            updates["username"] = new_username
    if body.email is not None:
        new_email = _normalize_email(body.email)
        if new_email != doc["email"]:
            existing = await db["admins"].find_one({"email": new_email}, {"_id": 1, "admin_id": 1})
            if existing is not None and existing.get("admin_id") != admin_id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Admin email is already in use.")
            updates["email"] = new_email
    if body.new_password:
        if not body.current_password or not verify_password(body.current_password, doc["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current admin password is incorrect.")
        updates["password_hash"] = hash_password(body.new_password)

    await db["admins"].update_one({"admin_id": admin_id}, {"$set": updates})
    updated = await db["admins"].find_one({"admin_id": admin_id}, {"_id": 0, "password_hash": 0})
    assert updated is not None
    updated["is_env_admin"] = False
    token, expires_at = create_admin_token(
        admin_id=admin_id,
        email=updated["email"],
        name=updated["name"],
    )
    return {"access_token": token, "expires_at": expires_at, "admin": updated}


# --- Users Management (Admin) ---
@router.get("/users")
async def admin_list_users(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["users"].find({}, {"_id": 0, "password_hash": 0, "otp_hash": 0}).sort("created_at", -1).to_list(length=300)
    return {"users": docs, "count": len(docs)}


@router.put("/users/{user_id}")
async def admin_update_user(
    user_id: str,
    body: AdminUserUpdateInput,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(user_id, "user_id")
    existing = await db["users"].find_one({"user_id": safe_id}, {"_id": 0})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    updates: dict[str, Any] = {"updated_at": _now_iso()}
    if body.name is not None:
        updates["name"] = body.name.strip()
    if body.email is not None:
        new_email = _normalize_email(body.email)
        if new_email != existing["email"]:
            dup = await db["users"].find_one({"email": new_email}, {"_id": 1, "user_id": 1})
            if dup is not None and dup.get("user_id") != safe_id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This email is already used by another user.")
            updates["email"] = new_email
    if body.preferred_language is not None:
        updates["preferred_language"] = body.preferred_language
    if body.new_password:
        updates["password_hash"] = hash_password(body.new_password)

    await db["users"].update_one({"user_id": safe_id}, {"$set": updates})
    updated = await db["users"].find_one({"user_id": safe_id}, {"_id": 0, "password_hash": 0})
    return {"user": updated}


@router.delete("/users/{user_id}")
async def admin_delete_user(user_id: str, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(user_id, "user_id")
    res = await db["users"].delete_one({"user_id": safe_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {"deleted": True, "user_id": safe_id}


@router.get("/overview")
async def admin_overview(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    counts = {}
    for coll in REQUIRED_COLLECTIONS:
        counts[coll] = await db[coll].count_documents({})

    routes = await db["routes"].find({}, {"_id": 0, "mode": 1, "active": 1}).to_list(length=300)
    active_routes = sum(1 for r in routes if r.get("active", True))
    closed_routes = len(routes) - active_routes
    mode_counts: dict[str, int] = {}
    for r in routes:
        m = r.get("mode", "other")
        mode_counts[m] = mode_counts.get(m, 0) + 1

    fb_docs = await db["feedback"].find({}, {"_id": 0, "status": 1}).to_list(length=300)
    feedback_by_status = {"open": 0, "reviewed": 0, "resolved": 0}
    for f in fb_docs:
        st = f.get("status", "open")
        if st in feedback_by_status:
            feedback_by_status[st] += 1

    return {
        "counts": counts,
        "active_routes": active_routes,
        "closed_routes": closed_routes,
        "mode_counts": mode_counts,
        "feedback_by_status": feedback_by_status,
    }


# --- Stops CRUD ---
@router.get("/stops")
async def admin_list_stops(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["stops"].find({}, {"_id": 0}).sort("name", 1).to_list(length=500)
    return {"stops": docs, "count": len(docs)}


@router.post("/stops", status_code=status.HTTP_201_CREATED)
async def admin_upsert_stop(payload: AdminStopInput, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(payload.stop_id, "stop_id")
    safe_city = validate_safe_id(payload.city_id, "city_id")
    doc = {
        "stop_id": safe_id,
        "city_id": safe_city,
        "name": payload.name.strip(),
        "name_te": payload.name_te.strip(),
        "name_hi": payload.name_hi.strip(),
        "aliases": [a.strip() for a in payload.aliases if a.strip()],
        "modes": list(payload.modes),
        "zone": payload.zone.strip(),
        "landmark": payload.landmark.strip(),
        "is_interchange": payload.is_interchange,
        "accessible": payload.accessible,
        "location": {"type": "Point", "coordinates": [payload.lng, payload.lat]},
        "is_sample_data": True,
        "updated_at": _now_iso(),
    }
    await db["stops"].update_one({"stop_id": safe_id}, {"$set": doc}, upsert=True)
    invalidate_graph_cache()
    return {"stop": doc}


@router.delete("/stops/{stop_id}")
async def admin_delete_stop(stop_id: str, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(stop_id, "stop_id")
    res = await db["stops"].delete_one({"stop_id": safe_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stop not found.")
    invalidate_graph_cache()
    return {"deleted": True, "stop_id": safe_id}


# --- Routes CRUD ---
@router.get("/routes")
async def admin_list_routes(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["routes"].find({}, {"_id": 0}).sort("name", 1).to_list(length=300)
    return {"routes": docs, "count": len(docs)}


@router.post("/routes", status_code=status.HTTP_201_CREATED)
async def admin_upsert_route(payload: AdminRouteInput, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(payload.route_id, "route_id")
    safe_city = validate_safe_id(payload.city_id, "city_id")
    safe_stops = [validate_safe_id(s, "stop_id") for s in payload.stop_ids]

    expected_segments = len(safe_stops) - 1
    seg_times = payload.segment_times_mins or [10] * expected_segments
    if len(seg_times) != expected_segments:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"segment_times_mins length ({len(seg_times)}) must equal stop count - 1 ({expected_segments}).",
        )

    now = _now_iso()
    doc = {
        "route_id": safe_id,
        "city_id": safe_city,
        "name": payload.name.strip(),
        "name_te": payload.name_te.strip(),
        "name_hi": payload.name_hi.strip(),
        "mode": payload.mode,
        "line_code": payload.line_code.strip(),
        "operator": payload.operator.strip(),
        "color": payload.color.strip(),
        "stop_ids": safe_stops,
        "bidirectional": payload.bidirectional,
        "active": payload.active,
        "notes": payload.notes.strip(),
        "is_sample_data": True,
        "updated_at": now,
    }
    await db["routes"].update_one({"route_id": safe_id}, {"$set": doc}, upsert=True)

    schedule_doc = {
        "schedule_id": f"SCH_{safe_id}",
        "city_id": safe_city,
        "route_id": safe_id,
        "headway_mins": payload.headway_mins,
        "first_departure": "06:00",
        "last_departure": "22:30",
        "service_days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "segment_times_mins": [max(1, int(t)) for t in seg_times],
        "is_sample_data": True,
        "updated_at": now,
    }
    await db["schedules"].update_one({"schedule_id": schedule_doc["schedule_id"]}, {"$set": schedule_doc}, upsert=True)
    invalidate_graph_cache()
    return {"route": doc, "schedule": schedule_doc}


@router.patch("/routes/{route_id}/toggle")
async def admin_toggle_route(route_id: str, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(route_id, "route_id")
    existing = await db["routes"].find_one({"route_id": safe_id}, {"_id": 0})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found.")
    new_active = not bool(existing.get("active", True))
    await db["routes"].update_one(
        {"route_id": safe_id},
        {"$set": {"active": new_active, "updated_at": _now_iso()}},
    )
    existing["active"] = new_active
    invalidate_graph_cache()
    return {"route": existing}


@router.delete("/routes/{route_id}")
async def admin_delete_route(route_id: str, _: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    safe_id = validate_safe_id(route_id, "route_id")
    res = await db["routes"].delete_one({"route_id": safe_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found.")
    await db["schedules"].delete_one({"route_id": safe_id})
    invalidate_graph_cache()
    return {"deleted": True, "route_id": safe_id}


# --- Fares CRUD ---
@router.get("/fares")
async def admin_list_fares(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["fares"].find({}, {"_id": 0}).sort("fare_id", 1).to_list(length=100)
    return {"fares": docs, "count": len(docs)}


@router.put("/fares/{fare_id}")
async def admin_update_fare(
    fare_id: str,
    payload: AdminFareUpdateInput,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(fare_id, "fare_id")
    existing = await db["fares"].find_one({"fare_id": safe_id}, {"_id": 0})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fare rule not found.")
    updates: dict[str, Any] = {
        "slabs": [s.model_dump() for s in payload.slabs],
        "smart_card_discount_pct": payload.smart_card_discount_pct,
        "notes": payload.notes.strip(),
        "updated_at": _now_iso(),
    }
    await db["fares"].update_one({"fare_id": safe_id}, {"$set": updates})
    existing.update(updates)
    invalidate_graph_cache()
    return {"fare": existing}


# --- Feedback Moderation ---
@router.get("/feedback")
async def admin_list_feedback(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["feedback"].find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return {"feedback": docs, "count": len(docs)}


@router.patch("/feedback/{feedback_id}")
async def admin_update_feedback(
    feedback_id: str,
    payload: AdminFeedbackStatusInput,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(feedback_id, "feedback_id")
    res = await db["feedback"].update_one(
        {"feedback_id": safe_id},
        {"$set": {"status": payload.status}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found.")
    doc = await db["feedback"].find_one({"feedback_id": safe_id}, {"_id": 0})
    return {"feedback": doc}


@router.post("/reseed")
async def admin_reseed(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    """Re-run idempotent Hyderabad + India CSV/JSON upsert seeder."""
    summary = await seed_database(db)
    invalidate_graph_cache()
    return {"status": "reseeded", "summary": summary}


# --- Disruption Management & Automation Triggers ---
class AdminDisruptionInput(BaseModel):
    title: str = Field(..., min_length=3, max_length=140)
    description: str = Field(..., min_length=3, max_length=600)
    source_type: Literal["admin_notice", "verified_feed", "simulated"] = "admin_notice"
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    affected_modes: list[TransitMode] = Field(default_factory=list, max_length=5)
    affected_route_ids: list[str] = Field(default_factory=list, max_length=30)
    affected_stop_ids: list[str] = Field(default_factory=list, max_length=30)
    expected_impact: str | None = Field(default=None, max_length=240)
    active: bool = True


class AdminDisruptionPatchInput(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=140)
    description: str | None = Field(default=None, min_length=3, max_length=600)
    severity: Literal["low", "medium", "high", "critical"] | None = None
    expected_impact: str | None = Field(default=None, max_length=240)
    active: bool | None = None


@router.get("/disruptions")
async def admin_list_disruptions(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    docs = await db["disruptions"].find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return {"disruptions": docs, "count": len(docs)}


@router.post("/disruptions", status_code=status.HTTP_201_CREATED)
async def admin_create_disruption(
    payload: AdminDisruptionInput,
    admin: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    now = _now_iso()
    dis_id = f"DIS_{uuid.uuid4().hex[:10]}"
    doc = {
        "disruption_id": dis_id,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "source_type": payload.source_type,
        "severity": payload.severity,
        "affected_modes": list(dict.fromkeys(payload.affected_modes)),
        "affected_route_ids": [validate_safe_id(rid, "route_id") for rid in payload.affected_route_ids],
        "affected_stop_ids": [validate_safe_id(sid, "stop_id") for sid in payload.affected_stop_ids],
        "expected_impact": payload.expected_impact.strip() if payload.expected_impact else None,
        "active": payload.active,
        "starts_at": now,
        "ends_at": None,
        "created_by": str(admin.get("sub", "admin")),
        "created_at": now,
        "updated_at": now,
    }
    await db["disruptions"].insert_one(doc)
    doc.pop("_id", None)
    scan_result = {"disruptions_checked": 0, "alerts_created": 0, "emails_sent": 0}
    if doc["active"]:
        scan_result = await process_disruption_alerts(db, disruption_id=dis_id)
    return {"disruption": doc, "alert_scan": scan_result}


@router.patch("/disruptions/{disruption_id}")
async def admin_update_disruption(
    disruption_id: str,
    payload: AdminDisruptionPatchInput,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(disruption_id, "disruption_id")
    updates: dict[str, Any] = {"updated_at": _now_iso()}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()
    if payload.severity is not None:
        updates["severity"] = payload.severity
    if payload.expected_impact is not None:
        updates["expected_impact"] = payload.expected_impact.strip()
    if payload.active is not None:
        updates["active"] = payload.active
    res = await db["disruptions"].update_one({"disruption_id": safe_id}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Disruption not found.")
    doc = await db["disruptions"].find_one({"disruption_id": safe_id}, {"_id": 0})
    if doc and doc.get("active"):
        await process_disruption_alerts(db, disruption_id=safe_id)
    return {"disruption": doc}


@router.delete("/disruptions/{disruption_id}")
async def admin_delete_disruption(
    disruption_id: str,
    _: dict = Depends(require_admin),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(disruption_id, "disruption_id")
    res = await db["disruptions"].delete_one({"disruption_id": safe_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Disruption not found.")
    return {"deleted": True, "disruption_id": safe_id}


@router.post("/automations/run")
async def admin_run_automations(_: dict = Depends(require_admin), db=Depends(get_db)) -> dict:
    """Manually trigger due reminder dispatch and disruption alert scanning."""
    reminders_res = await process_due_reminders(db)
    disruptions_res = await process_disruption_alerts(db)
    return {"reminders": reminders_res, "disruptions": disruptions_res}
