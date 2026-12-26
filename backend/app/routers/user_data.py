"""User-scoped anonymous journey history, checklists, reminders, and feedback endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.db.client import get_db
from app.security.user_auth import get_effective_owner_id
from app.security.validators import validate_safe_id
from app.services.automations import schedule_journey_reminders

router = APIRouter(prefix="/api", tags=["user_data"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SaveJourneyRequest(BaseModel):
    from_stop_id: str = Field(..., min_length=2, max_length=64)
    from_name: str = Field(..., min_length=1, max_length=120)
    to_stop_id: str = Field(..., min_length=2, max_length=64)
    to_name: str = Field(..., min_length=1, max_length=120)
    preferences: dict[str, Any] = Field(default_factory=dict)
    selected_route: dict[str, Any]
    label: str = Field(default="", max_length=120)
    departure_at: str | None = Field(default=None, max_length=64)
    auto_remind: bool = False
    remind_10m_enabled: bool = True


class ChecklistItemInput(BaseModel):
    item_id: str | None = None
    text: str = Field(..., min_length=1, max_length=200)
    done: bool = False
    category: str = Field(default="general", max_length=40)


class CreateChecklistRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    journey_id: str | None = Field(default=None, max_length=64)
    items: list[ChecklistItemInput] = Field(default_factory=list, max_length=40)


class UpdateChecklistRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    items: list[ChecklistItemInput] | None = Field(default=None, max_length=40)


class CreateReminderRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    notes: str = Field(default="", max_length=300)
    remind_at: str = Field(..., min_length=4, max_length=64)
    journey_id: str | None = Field(default=None, max_length=64)


class UpdateReminderRequest(BaseModel):
    completed: bool | None = None
    title: str | None = Field(default=None, min_length=1, max_length=120)
    remind_at: str | None = Field(default=None, min_length=4, max_length=64)
    status: Literal["scheduled", "sent", "completed", "cancelled", "expired"] | None = None


class CreateFeedbackRequest(BaseModel):
    target_type: Literal["route", "stop", "ticketing", "app", "other"] = "route"
    target_id: str | None = Field(default=None, max_length=64)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=2, max_length=1000)


# --- Saved Journeys ---
@router.get("/journeys")
async def list_journeys(anon_id: str = Depends(get_effective_owner_id), db=Depends(get_db)) -> dict:
    docs = (
        await db["journeys"]
        .find({"anon_user_id": anon_id}, {"_id": 0})
        .sort("created_at", -1)
        .limit(50)
        .to_list(length=50)
    )
    return {"journeys": docs, "count": len(docs)}


@router.post("/journeys", status_code=status.HTTP_201_CREATED)
async def save_journey(
    payload: SaveJourneyRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    validate_safe_id(payload.from_stop_id, "from_stop_id")
    validate_safe_id(payload.to_stop_id, "to_stop_id")
    doc = {
        "journey_id": f"JRN_{uuid.uuid4().hex[:12]}",
        "anon_user_id": anon_id,
        "city_id": "hyderabad",
        "from_stop_id": payload.from_stop_id,
        "from_name": payload.from_name,
        "to_stop_id": payload.to_stop_id,
        "to_name": payload.to_name,
        "preferences": payload.preferences,
        "selected_route": payload.selected_route,
        "label": payload.label or f"{payload.from_name} → {payload.to_name}",
        "departure_at": payload.departure_at,
        "auto_remind": payload.auto_remind,
        "remind_10m_enabled": payload.remind_10m_enabled,
        "created_at": _now_iso(),
    }
    await db["journeys"].insert_one(doc)
    doc.pop("_id", None)
    scheduled_reminders = await schedule_journey_reminders(
        db,
        owner_id=anon_id,
        journey_id=doc["journey_id"],
        from_name=payload.from_name,
        to_name=payload.to_name,
        departure_at=payload.departure_at,
        auto_remind=payload.auto_remind,
        remind_10m_enabled=payload.remind_10m_enabled,
    )
    return {"journey": doc, "scheduled_reminders": scheduled_reminders}


@router.delete("/journeys/{journey_id}")
async def delete_journey(
    journey_id: str,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(journey_id, "journey_id")
    res = await db["journeys"].delete_one({"journey_id": safe_id, "anon_user_id": anon_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Journey not found.")
    return {"deleted": True, "journey_id": safe_id}


# --- Travel Checklists ---
@router.get("/checklists")
async def list_checklists(anon_id: str = Depends(get_effective_owner_id), db=Depends(get_db)) -> dict:
    docs = (
        await db["checklists"]
        .find({"anon_user_id": anon_id}, {"_id": 0})
        .sort("updated_at", -1)
        .limit(30)
        .to_list(length=30)
    )
    return {"checklists": docs, "count": len(docs)}


@router.post("/checklists", status_code=status.HTTP_201_CREATED)
async def create_checklist(
    payload: CreateChecklistRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    now = _now_iso()
    items = [
        {
            "item_id": item.item_id or f"CHK_ITEM_{uuid.uuid4().hex[:8]}",
            "text": item.text.strip(),
            "done": bool(item.done),
            "category": item.category,
        }
        for item in payload.items
    ]
    doc = {
        "checklist_id": f"CHK_{uuid.uuid4().hex[:10]}",
        "anon_user_id": anon_id,
        "journey_id": validate_safe_id(payload.journey_id, "journey_id") if payload.journey_id else None,
        "title": payload.title.strip(),
        "items": items,
        "created_at": now,
        "updated_at": now,
    }
    await db["checklists"].insert_one(doc)
    doc.pop("_id", None)
    return {"checklist": doc}


@router.patch("/checklists/{checklist_id}")
async def update_checklist(
    checklist_id: str,
    payload: UpdateChecklistRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(checklist_id, "checklist_id")
    updates: dict[str, Any] = {"updated_at": _now_iso()}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.items is not None:
        updates["items"] = [
            {
                "item_id": item.item_id or f"CHK_ITEM_{uuid.uuid4().hex[:8]}",
                "text": item.text.strip(),
                "done": bool(item.done),
                "category": item.category,
            }
            for item in payload.items
        ]
    res = await db["checklists"].update_one(
        {"checklist_id": safe_id, "anon_user_id": anon_id},
        {"$set": updates},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checklist not found.")
    doc = await db["checklists"].find_one({"checklist_id": safe_id, "anon_user_id": anon_id}, {"_id": 0})
    return {"checklist": doc}


@router.delete("/checklists/{checklist_id}")
async def delete_checklist(
    checklist_id: str,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(checklist_id, "checklist_id")
    res = await db["checklists"].delete_one({"checklist_id": safe_id, "anon_user_id": anon_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checklist not found.")
    return {"deleted": True, "checklist_id": safe_id}


# --- Reminders ---
@router.get("/reminders")
async def list_reminders(anon_id: str = Depends(get_effective_owner_id), db=Depends(get_db)) -> dict:
    docs = (
        await db["reminders"]
        .find({"anon_user_id": anon_id}, {"_id": 0})
        .sort("remind_at", 1)
        .limit(50)
        .to_list(length=50)
    )
    return {"reminders": docs, "count": len(docs)}


@router.post("/reminders", status_code=status.HTTP_201_CREATED)
async def create_reminder(
    payload: CreateReminderRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    doc = {
        "reminder_id": f"REM_{uuid.uuid4().hex[:10]}",
        "anon_user_id": anon_id,
        "journey_id": validate_safe_id(payload.journey_id, "journey_id") if payload.journey_id else None,
        "title": payload.title.strip(),
        "notes": payload.notes.strip(),
        "remind_at": payload.remind_at.strip(),
        "kind": "manual",
        "status": "scheduled",
        "completed": False,
        "sent_at": None,
        "created_at": _now_iso(),
    }
    await db["reminders"].insert_one(doc)
    doc.pop("_id", None)
    return {"reminder": doc}


@router.patch("/reminders/{reminder_id}")
async def update_reminder(
    reminder_id: str,
    payload: UpdateReminderRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(reminder_id, "reminder_id")
    updates: dict[str, Any] = {}
    if payload.completed is not None:
        updates["completed"] = payload.completed
        if payload.status is None:
            updates["status"] = "completed" if payload.completed else "scheduled"
    if payload.status is not None:
        updates["status"] = payload.status
        if payload.status in ("cancelled", "completed", "expired"):
            updates["completed"] = True
        elif payload.status == "scheduled":
            updates["completed"] = False
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.remind_at is not None:
        updates["remind_at"] = payload.remind_at.strip()
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields to update.")
    res = await db["reminders"].update_one(
        {"reminder_id": safe_id, "anon_user_id": anon_id},
        {"$set": updates},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reminder not found.")
    doc = await db["reminders"].find_one({"reminder_id": safe_id, "anon_user_id": anon_id}, {"_id": 0})
    return {"reminder": doc}


@router.delete("/reminders/{reminder_id}")
async def delete_reminder(
    reminder_id: str,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(reminder_id, "reminder_id")
    res = await db["reminders"].delete_one({"reminder_id": safe_id, "anon_user_id": anon_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reminder not found.")
    return {"deleted": True, "reminder_id": safe_id}


# --- Feedback ---
@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: CreateFeedbackRequest,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    target_id = validate_safe_id(payload.target_id, "target_id") if payload.target_id else None
    doc = {
        "feedback_id": f"FB_{uuid.uuid4().hex[:10]}",
        "anon_user_id": anon_id,
        "target_type": payload.target_type,
        "target_id": target_id,
        "rating": payload.rating,
        "comment": payload.comment.strip(),
        "status": "open",
        "created_at": _now_iso(),
    }
    await db["feedback"].insert_one(doc)
    doc.pop("_id", None)
    return {"feedback": doc}


@router.get("/feedback/mine")
async def list_my_feedback(anon_id: str = Depends(get_effective_owner_id), db=Depends(get_db)) -> dict:
    docs = (
        await db["feedback"]
        .find({"anon_user_id": anon_id}, {"_id": 0})
        .sort("created_at", -1)
        .limit(20)
        .to_list(length=20)
    )
    return {"feedback": docs, "count": len(docs)}


# --- Notification Centre ---
@router.get("/notifications")
async def list_notifications(anon_id: str = Depends(get_effective_owner_id), db=Depends(get_db)) -> dict:
    docs = (
        await db["notifications"]
        .find({"user_id": anon_id}, {"_id": 0})
        .sort("created_at", -1)
        .limit(50)
        .to_list(length=50)
    )
    unread_count = sum(1 for d in docs if not d.get("read", False))
    return {"notifications": docs, "count": len(docs), "unread_count": unread_count}


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(notification_id, "notification_id")
    res = await db["notifications"].update_one(
        {"notification_id": safe_id, "user_id": anon_id},
        {"$set": {"read": True, "read_at": _now_iso()}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    doc = await db["notifications"].find_one({"notification_id": safe_id, "user_id": anon_id}, {"_id": 0})
    return {"notification": doc}


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    res = await db["notifications"].update_many(
        {"user_id": anon_id, "read": False},
        {"$set": {"read": True, "read_at": _now_iso()}},
    )
    return {"updated": int(getattr(res, "modified_count", 0))}


@router.delete("/notifications/{notification_id}")
async def delete_notification(
    notification_id: str,
    anon_id: str = Depends(get_effective_owner_id),
    db=Depends(get_db),
) -> dict:
    safe_id = validate_safe_id(notification_id, "notification_id")
    res = await db["notifications"].delete_one({"notification_id": safe_id, "user_id": anon_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    return {"deleted": True, "notification_id": safe_id}


# --- Active Disruption Notices (Public Read) ---
@router.get("/disruptions")
async def list_active_disruptions(db=Depends(get_db)) -> dict:
    docs = (
        await db["disruptions"]
        .find({"active": True}, {"_id": 0})
        .sort("created_at", -1)
        .limit(30)
        .to_list(length=30)
    )
    return {"disruptions": docs, "count": len(docs)}
