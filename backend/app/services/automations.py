"""Persistent MongoDB-backed automations for Journey Reminders and Disruption Alerts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from urllib.parse import quote
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import get_settings
from app.routing.dijkstra import plan_journey
from app.routing.graph import TransitGraph
from app.routing.models import PlannerPreferences
from app.services.email_service import (
    EmailConfigError,
    EmailDeliveryError,
    is_email_configured,
    send_disruption_alert_email,
    send_journey_reminder_email,
)

logger = logging.getLogger(__name__)

try:
    IST_TZ = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST_TZ = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_ist_datetime(value: str | None) -> datetime | None:
    """Parse an ISO timestamp string, defaulting naive timestamps to Asia/Kolkata."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST_TZ)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def format_ist_display(dt: datetime) -> str:
    """Format a datetime in Asia/Kolkata for user-facing alerts and emails."""
    local_dt = dt.astimezone(IST_TZ)
    return local_dt.strftime("%d %b %Y, %I:%M %p IST")


async def schedule_journey_reminders(
    db,
    *,
    owner_id: str,
    journey_id: str,
    from_name: str,
    to_name: str,
    departure_at: str | None,
    auto_remind: bool,
    remind_10m_enabled: bool,
) -> list[dict]:
    """Create or refresh persistent 30m and optional 10m reminders for a saved journey."""
    now_iso = now_utc().isoformat()
    # Cancel any prior scheduled auto reminders for this journey to prevent duplicates
    await db["reminders"].update_many(
        {
            "anon_user_id": owner_id,
            "journey_id": journey_id,
            "kind": {"$in": ["auto_30m", "auto_10m"]},
            "status": "scheduled",
        },
        {"$set": {"status": "cancelled", "completed": True}},
    )

    if not auto_remind or not departure_at:
        return []

    dep_dt = parse_ist_datetime(departure_at)
    if dep_dt is None:
        return []

    current = now_utc()
    if dep_dt <= current:
        return []

    created: list[dict] = []
    offsets: list[tuple[int, str]] = [(30, "auto_30m")]
    if remind_10m_enabled:
        offsets.append((10, "auto_10m"))

    for offset_mins, kind in offsets:
        remind_dt = dep_dt - timedelta(minutes=offset_mins)
        if remind_dt <= current:
            # If departure is still in the future within this window, skip past 30m if 10m is still ahead
            if offset_mins == 30 and (dep_dt - current) > timedelta(minutes=12):
                remind_dt = current + timedelta(seconds=5)
            elif offset_mins == 10 and (dep_dt - current) > timedelta(minutes=1):
                remind_dt = current + timedelta(seconds=5)
            else:
                continue

        doc = {
            "reminder_id": f"REM_{uuid.uuid4().hex[:10]}",
            "anon_user_id": owner_id,
            "journey_id": journey_id,
            "title": f"{from_name} → {to_name} ({offset_mins}m before departure)",
            "remind_at": remind_dt.isoformat(),
            "departure_at": dep_dt.isoformat(),
            "offset_mins": offset_mins,
            "kind": kind,
            "status": "scheduled",
            "completed": False,
            "sent_at": None,
            "created_at": now_iso,
        }
        await db["reminders"].insert_one(doc)
        doc.pop("_id", None)
        created.append(doc)

    return created


async def process_due_reminders(db) -> dict[str, int]:
    """Expire past reminders and dispatch due scheduled reminders via dashboard + SMTP."""
    current = now_utc()
    now_iso = current.isoformat()
    settings = get_settings()

    # 1. Expire scheduled reminders whose departure_at (or remind_at + 1h) has passed
    scheduled_docs = await db["reminders"].find(
        {"status": "scheduled", "completed": False},
        {"_id": 0},
    ).to_list(length=500)

    expired_count = 0
    processed_count = 0
    emails_sent = 0

    for rem in scheduled_docs:
        rem_id = rem["reminder_id"]
        dep_dt = parse_ist_datetime(rem.get("departure_at"))
        rem_dt = parse_ist_datetime(rem.get("remind_at"))
        if rem_dt is None:
            continue

        # Expire if departure already passed by > 5 minutes
        if dep_dt is not None and current > dep_dt + timedelta(minutes=5):
            await db["reminders"].update_one(
                {"reminder_id": rem_id, "status": "scheduled"},
                {"$set": {"status": "expired", "completed": True}},
            )
            expired_count += 1
            continue

        if rem_dt > current:
            continue

        # Atomically claim this reminder so it cannot fire twice
        claim = await db["reminders"].update_one(
            {"reminder_id": rem_id, "status": "scheduled"},
            {"$set": {"status": "sent", "completed": True, "sent_at": now_iso}},
        )
        if getattr(claim, "modified_count", 0) == 0:
            continue

        processed_count += 1
        owner_id = rem["anon_user_id"]
        journey_id = rem.get("journey_id")
        journey = None
        if journey_id:
            journey = await db["journeys"].find_one({"journey_id": journey_id}, {"_id": 0})

        user_doc = await db["users"].find_one({"user_id": owner_id}, {"_id": 0, "password_hash": 0, "otp_hash": 0})

        route = (journey or {}).get("selected_route", {})
        origin_name = (
            (journey or {}).get("from_name")
            or (route.get("boarding_stop") or {}).get("name")
            or route.get("origin_name")
            or (journey or {}).get("from_stop_id")
            or "Origin"
        )
        dest_name = (
            (journey or {}).get("to_name")
            or (route.get("destination_stop") or {}).get("name")
            or route.get("destination_name")
            or (journey or {}).get("to_stop_id")
            or "Destination"
        )
        if journey and journey.get("label"):
            title_summary = journey["label"]
        else:
            title_summary = f"{origin_name} → {dest_name}"

        dep_display = format_ist_display(dep_dt) if dep_dt else format_ist_display(rem_dt)
        offset_mins = int(rem.get("offset_mins") or 30)
        duration_mins = int(route.get("total_time_mins") or 0)
        fare_inr = int(route.get("total_fare_inr") or 0)
        transfers = int(route.get("transfers") or 0)
        instructions = [
            leg.get("instruction_en", "")
            for leg in route.get("legs", [])
            if leg.get("instruction_en")
        ]
        if not instructions:
            instructions = [rem.get("title", "Check your saved journey in HydraTransit AI.")]

        origin_param = (journey or {}).get("from_name") or (journey or {}).get("from_stop_id") or ""
        dest_param = (journey or {}).get("to_name") or (journey or {}).get("to_stop_id") or ""
        reopen_url = (
            f"{settings.app_base_url.rstrip('/')}/?from={quote(origin_param)}&to={quote(dest_param)}"
            if origin_param and dest_param
            else settings.app_base_url
        )
        dedup_key = f"reminder:{rem_id}"
        existing_notif = await db["notifications"].find_one({"dedup_key": dedup_key}, {"_id": 1})

        email_sent = False
        if (
            user_doc
            and user_doc.get("email_verified", True)
            and user_doc.get("email_notifications_enabled", True)
            and is_email_configured()
        ):
            try:
                await send_journey_reminder_email(
                    user_doc["email"],
                    user_doc["name"],
                    source_name=origin_name,
                    dest_name=dest_name,
                    departure_display=dep_display,
                    duration_mins=duration_mins,
                    fare_inr=fare_inr,
                    transfers=transfers,
                    instructions=instructions,
                    reopen_url=reopen_url,
                    minutes_before=offset_mins,
                )
                email_sent = True
                emails_sent += 1
            except (EmailConfigError, EmailDeliveryError) as exc:
                logger.warning("Reminder email failed for %s: %s", rem_id, exc)

        if existing_notif is None:
            notif_doc = {
                "notification_id": f"NTF_{uuid.uuid4().hex[:12]}",
                "user_id": owner_id,
                "type": "reminder",
                "title": f"Journey Reminder ({offset_mins}m): {title_summary}",
                "message": (
                    f"Departure at {dep_display}. Est. {duration_mins} min, ₹{fare_inr}, "
                    f"{transfers} transfer(s)."
                ),
                "read": False,
                "journey_id": journey_id,
                "disruption_id": None,
                "reminder_id": rem_id,
                "dedup_key": dedup_key,
                "alternative_route": None,
                "extra_time_mins": None,
                "extra_fare_inr": None,
                "email_sent": email_sent,
                "created_at": now_iso,
                "read_at": None,
            }
            await db["notifications"].insert_one(notif_doc)

    return {"processed": processed_count, "emails_sent": emails_sent, "expired": expired_count}


async def process_disruption_alerts(db, *, disruption_id: str | None = None) -> dict[str, int]:
    """Compare active disruption records against saved journeys and alert affected commuters."""
    query: dict = {"active": True}
    if disruption_id:
        query["disruption_id"] = disruption_id

    disruptions = await db["disruptions"].find(query, {"_id": 0}).to_list(length=100)
    if not disruptions:
        return {"disruptions_checked": 0, "alerts_created": 0, "emails_sent": 0}

    journeys = await db["journeys"].find({}, {"_id": 0}).sort("created_at", -1).to_list(length=500)
    if not journeys:
        return {"disruptions_checked": len(disruptions), "alerts_created": 0, "emails_sent": 0}

    current = now_utc()
    settings = get_settings()
    graph: TransitGraph | None = None
    alerts_created = 0
    emails_sent = 0

    for dis in disruptions:
        dis_id = dis["disruption_id"]
        aff_modes = set(dis.get("affected_modes", []))
        aff_routes = set(dis.get("affected_route_ids", []))
        aff_stops = set(dis.get("affected_stop_ids", []))
        if not (aff_modes or aff_routes or aff_stops):
            continue

        for j in journeys:
            # Only alert on upcoming journeys (or saved journeys without a past departure_at)
            dep_dt = parse_ist_datetime(j.get("departure_at"))
            if dep_dt is not None and dep_dt < current - timedelta(hours=1):
                continue

            route = j.get("selected_route", {})
            j_modes = set(route.get("modes_used", []))
            j_routes = set(route.get("route_ids_used", []))
            j_stops = set(route.get("stop_ids_used", []))

            if not (
                (aff_modes and (aff_modes & j_modes))
                or (aff_routes and (aff_routes & j_routes))
                or (aff_stops and (aff_stops & j_stops))
            ):
                continue

            owner_id = j["anon_user_id"]
            journey_id = j["journey_id"]
            dedup_key = f"disruption:{dis_id}:journey:{journey_id}:user:{owner_id}"
            existing = await db["notifications"].find_one({"dedup_key": dedup_key}, {"_id": 1})
            if existing is not None:
                continue

            if graph is None:
                graph = await TransitGraph.load_from_db(db, city_id="all")

            # Compute deterministic Dijkstra alternative avoiding disrupted routes/modes
            alt_option = None
            extra_time_mins: int | None = None
            extra_fare_inr: int | None = None
            try:
                prefs = PlannerPreferences(
                    closed_route_ids=list(aff_routes),
                    closed_modes=list(aff_modes),  # type: ignore[arg-type]
                )
                alt_plan = plan_journey(graph, j["from_stop_id"], j["to_stop_id"], prefs)
                if alt_plan.options:
                    pick = alt_plan.picks.get("balanced") or alt_plan.picks.get("fastest")
                    best_alt = (
                        next((o for o in alt_plan.options if pick and o.option_id == pick.option_id), None)
                        or alt_plan.options[0]
                    )
                    alt_option = best_alt.model_dump()
                    orig_time = int(route.get("total_time_mins") or 0)
                    orig_fare = int(route.get("total_fare_inr") or 0)
                    extra_time_mins = max(0, best_alt.total_time_mins - orig_time) if orig_time else None
                    extra_fare_inr = best_alt.total_fare_inr - orig_fare if orig_fare else None
            except Exception as exc:
                logger.warning("Alternative route computation failed for %s: %s", journey_id, exc)

            origin_label = j.get("from_stop_id", "Origin")
            dest_label = j.get("to_stop_id", "Destination")
            if graph and j.get("from_stop_id") in graph.stops_by_id:
                origin_label = graph.stops_by_id[j["from_stop_id"]]["name"]
            if graph and j.get("to_stop_id") in graph.stops_by_id:
                dest_label = graph.stops_by_id[j["to_stop_id"]]["name"]

            source_badge = {
                "verified_feed": "Verified Feed",
                "admin_notice": "Admin Notice",
                "simulated": "Simulated Disruption",
            }.get(dis.get("source_type", "admin_notice"), "Admin Notice")

            alt_summary = (
                f"Alternative: {alt_option['total_time_mins']} min · ₹{alt_option['total_fare_inr']} · "
                f"{alt_option['transfers']} transfer(s)"
                if alt_option
                else "No direct transit alternative found with current closures."
            )

            email_sent = False
            user_doc = await db["users"].find_one({"user_id": owner_id}, {"_id": 0, "password_hash": 0, "otp_hash": 0})
            if (
                user_doc
                and user_doc.get("email_verified", True)
                and user_doc.get("email_notifications_enabled", True)
                and is_email_configured()
            ):
                try:
                    await send_disruption_alert_email(
                        user_doc["email"],
                        user_doc["name"],
                        affected_service=f"{source_badge}: {', '.join(dis.get('affected_modes', []) or ['Transit'])}",
                        affected_target=dis["title"],
                        disruption_description=dis["description"],
                        expected_impact=dis.get("expected_impact") or "Verify before travel; allow extra buffer time.",
                        original_journey=f"{origin_label} → {dest_label} ({route.get('total_time_mins', '?')} min, ₹{route.get('total_fare_inr', '?')})",
                        suggested_alternative=alt_summary,
                        alternative_url=f"{settings.app_base_url.rstrip('/')}/?from={quote(origin_label)}&to={quote(dest_label)}",
                    )
                    email_sent = True
                    emails_sent += 1
                except (EmailConfigError, EmailDeliveryError) as exc:
                    logger.warning("Disruption alert email failed for %s: %s", journey_id, exc)

            notif_doc = {
                "notification_id": f"NTF_{uuid.uuid4().hex[:12]}",
                "user_id": owner_id,
                "type": "disruption",
                "title": f"[{source_badge}] {dis['title']} ({origin_label} → {dest_label})",
                "message": f"{dis['description']} {alt_summary}",
                "read": False,
                "journey_id": journey_id,
                "disruption_id": dis_id,
                "reminder_id": None,
                "dedup_key": dedup_key,
                "alternative_route": alt_option,
                "extra_time_mins": extra_time_mins,
                "extra_fare_inr": extra_fare_inr,
                "email_sent": email_sent,
                "created_at": current.isoformat(),
                "read_at": None,
            }
            await db["notifications"].insert_one(notif_doc)
            alerts_created += 1

    return {
        "disruptions_checked": len(disruptions),
        "alerts_created": alerts_created,
        "emails_sent": emails_sent,
    }
