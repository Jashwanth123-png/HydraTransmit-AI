"""Transit stops, route planning, fare lookup, ticketing info, and disruption simulation endpoints."""

from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db.client import get_db
from app.routing.dijkstra import plan_journey
from app.routing.fare_engine import select_fare_rule
from app.routing.graph import TransitGraph, haversine_m, to_stop_summary
from app.routing.models import PlanResult, PlannerPreferences, TransitMode
from app.security.validators import escape_search_regex, validate_safe_id

router = APIRouter(prefix="/api", tags=["transit"])


class PlanRequest(BaseModel):
    from_stop: str = Field(..., min_length=1, max_length=120)
    to_stop: str = Field(..., min_length=1, max_length=120)
    city_id: str = Field(default="all", min_length=2, max_length=40)
    preferences: PlannerPreferences = Field(default_factory=PlannerPreferences)


class FareLookupRequest(BaseModel):
    mode: TransitMode
    stops_count: int = Field(default=3, ge=0, le=99)
    route_id: str | None = Field(default=None, max_length=64)
    use_smart_card: bool = False


class DisruptionRequest(BaseModel):
    from_stop: str = Field(..., min_length=1, max_length=120)
    to_stop: str = Field(..., min_length=1, max_length=120)
    closed_route_ids: list[str] = Field(default_factory=list, max_length=20)
    closed_modes: list[TransitMode] = Field(default_factory=list, max_length=5)
    preferences: PlannerPreferences = Field(default_factory=PlannerPreferences)


@router.get("/stops")
async def search_stops(
    q: str = Query(default="", max_length=80),
    mode: TransitMode | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=250),
    db=Depends(get_db),
) -> dict:
    """Autocomplete and list stops across India & Hyderabad using escaped regex + typo fallback."""
    query: dict = {}
    if mode is not None:
        query["modes"] = mode
    cleaned_q = q.strip()
    if cleaned_q:
        pattern = escape_search_regex(cleaned_q)
        query["$or"] = [
            {"name": {"$regex": pattern, "$options": "i"}},
            {"name_te": {"$regex": pattern, "$options": "i"}},
            {"name_hi": {"$regex": pattern, "$options": "i"}},
            {"aliases": {"$regex": pattern, "$options": "i"}},
            {"landmark": {"$regex": pattern, "$options": "i"}},
        ]

    docs = await db["stops"].find(query, {"_id": 0}).sort("name", 1).limit(limit).to_list(length=limit)
    if not docs and cleaned_q and any(ch.isalnum() for ch in cleaned_q):
        graph = await TransitGraph.load_from_db(db, city_id="all")
        exact_doc, suggestions = graph.resolve_stop(cleaned_q)
        if exact_doc is not None:
            docs = [exact_doc]
        elif suggestions:
            sug_ids = {s.stop_id for s in suggestions}
            docs = [graph.stops_by_id[sid] for sid in sug_ids if sid in graph.stops_by_id]
    return {
        "stops": [to_stop_summary(d).model_dump() for d in docs],
        "count": len(docs),
        "data_disclaimer": get_settings().data_disclaimer,
    }


@router.get("/stops/nearby")
async def nearby_stops(
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    radius_m: int = Query(default=2500, ge=100, le=3000000),
    limit: int = Query(default=5, ge=1, le=20),
    db=Depends(get_db),
) -> dict:
    """Find nearest transit stops using MongoDB 2dsphere index, with all-India nearest-hub fallback."""
    query = {
        "location": {
            "$near": {
                "$geometry": {"type": "Point", "coordinates": [lng, lat]},
                "$maxDistance": radius_m,
            }
        },
    }
    docs = await db["stops"].find(query, {"_id": 0}).limit(limit).to_list(length=limit)
    snapped_fallback = False

    if not docs:
        snapped_fallback = True
        all_docs = await db["stops"].find({}, {"_id": 0}).to_list(length=1000)
        scored = []
        for doc in all_docs:
            coords = doc["location"]["coordinates"]
            dist_m = haversine_m(lat, lng, float(coords[1]), float(coords[0]))
            scored.append((dist_m, doc))
        scored.sort(key=lambda item: item[0])
        docs = [d for _, d in scored[:limit]]

    stops_payload = []
    for doc in docs:
        summary = to_stop_summary(doc).model_dump()
        coords = doc["location"]["coordinates"]
        dist_m = haversine_m(lat, lng, float(coords[1]), float(coords[0]))
        summary["distance_km"] = round(dist_m / 1000.0, 1)
        stops_payload.append(summary)

    return {
        "stops": stops_payload,
        "count": len(stops_payload),
        "snapped_fallback": snapped_fallback,
        "data_disclaimer": get_settings().data_disclaimer,
    }


@router.get("/stops/{stop_id}")
async def get_stop_detail(stop_id: str, db=Depends(get_db)) -> dict:
    """Return full details, serving routes, and walking transfers for a stop."""
    safe_id = validate_safe_id(stop_id, "stop_id")
    stop = await db["stops"].find_one({"stop_id": safe_id}, {"_id": 0})
    if stop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stop not found.")

    routes = await db["routes"].find(
        {"city_id": stop["city_id"], "stop_ids": safe_id},
        {"_id": 0, "route_id": 1, "name": 1, "name_te": 1, "name_hi": 1, "mode": 1, "line_code": 1, "color": 1, "active": 1},
    ).to_list(length=50)
    transfers = await db["transfers"].find(
        {"$or": [{"from_stop_id": safe_id}, {"to_stop_id": safe_id}]},
        {"_id": 0},
    ).to_list(length=30)

    return {
        "stop": stop,
        "routes": routes,
        "transfers": transfers,
        "data_disclaimer": get_settings().data_disclaimer,
    }


@router.post("/plan", response_model=PlanResult)
async def plan_route_endpoint(payload: PlanRequest, db=Depends(get_db)) -> PlanResult:
    """Compute deterministic multi-modal routes, curated picks, and fallbacks from MongoDB."""
    city_id = validate_safe_id(payload.city_id, "city_id")
    graph = await TransitGraph.load_from_db(db, city_id=city_id)
    return plan_journey(graph, payload.from_stop, payload.to_stop, payload.preferences)


@router.post("/fare")
async def lookup_fare_endpoint(payload: FareLookupRequest, db=Depends(get_db)) -> dict:
    """Calculate exact fare from MongoDB fares slabs for a given mode/route/stop count."""
    if payload.route_id:
        validate_safe_id(payload.route_id, "route_id")

    fares = await db["fares"].find({"city_id": "hyderabad"}, {"_id": 0}).to_list(length=50)
    rule = select_fare_rule(fares, payload.mode, payload.route_id)
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No fare rule found for mode={payload.mode}.",
        )

    slabs = rule["slabs"]
    base_fare = float(slabs[-1]["fare"])
    for slab in slabs:
        if slab["min_units"] <= payload.stops_count <= slab["max_units"]:
            base_fare = float(slab["fare"])
            break

    discount_pct = float(rule.get("smart_card_discount_pct", 0.0))
    final_fare = round(base_fare * (1.0 - discount_pct / 100.0)) if payload.use_smart_card and discount_pct > 0 else base_fare

    return {
        "fare_id": rule["fare_id"],
        "mode": payload.mode,
        "route_id": payload.route_id,
        "stops_count": payload.stops_count,
        "currency": rule.get("currency", "INR"),
        "base_fare_inr": base_fare,
        "smart_card_discount_pct": discount_pct if payload.use_smart_card else 0,
        "final_fare_inr": float(final_fare),
        "notes": rule.get("notes", ""),
        "data_disclaimer": get_settings().data_disclaimer,
    }


@router.get("/ticketing")
async def get_ticketing_info(
    mode: Literal["metro", "bus", "mmts", "train", "walk", "general"] | None = Query(default=None),
    db=Depends(get_db),
) -> dict:
    """Return mode-specific ticketing and boarding procedures."""
    query: dict = {}
    if mode is not None:
        query["mode"] = mode
    docs = await db["ticketing_info"].find(query, {"_id": 0}).to_list(length=20)
    return {
        "ticketing": docs,
        "count": len(docs),
        "data_disclaimer": get_settings().data_disclaimer,
    }


@router.post("/disruptions/simulate")
async def simulate_disruption(payload: DisruptionRequest, db=Depends(get_db)) -> dict:
    """Compare normal baseline routes against a live simulated disruption and explain the detour."""
    graph = await TransitGraph.load_from_db(db, city_id="all")

    safe_closed_routes = [validate_safe_id(r, "route_id") for r in payload.closed_route_ids]
    baseline_prefs = payload.preferences.model_copy(update={"closed_route_ids": [], "closed_modes": []})
    disrupted_prefs = payload.preferences.model_copy(
        update={"closed_route_ids": safe_closed_routes, "closed_modes": payload.closed_modes}
    )

    baseline = plan_journey(graph, payload.from_stop, payload.to_stop, baseline_prefs)
    disrupted = plan_journey(graph, payload.from_stop, payload.to_stop, disrupted_prefs)

    delta_summary = {
        "has_impact": False,
        "time_diff_mins": 0,
        "fare_diff_inr": 0.0,
        "transfer_diff": 0,
        "closed_routes": [
            graph.routes_by_id[r]["name"] if r in graph.routes_by_id else r for r in safe_closed_routes
        ],
        "closed_modes": list(payload.closed_modes),
        "explanation_en": "No disruption selected or baseline route is unaffected.",
        "explanation_te": "ఎటువంటి అంతరాయం ఎంచుకోలేదు లేదా ప్రధాన మార్గంపై ప్రభావం లేదు.",
        "explanation_hi": "कोई व्यवधान नहीं चुना गया या मुख्य मार्ग प्रभावित नहीं है।",
    }

    if baseline.options and disrupted.options:
        b0 = baseline.options[0]
        d0 = disrupted.options[0]
        affected = any(r in safe_closed_routes for r in b0.route_ids_used) or any(
            m in payload.closed_modes for m in b0.modes_used
        )
        t_diff = d0.total_time_mins - b0.total_time_mins
        f_diff = round(d0.total_fare_inr - b0.total_fare_inr, 2)
        tr_diff = d0.transfers - b0.transfers
        if affected:
            alt_modes = " + ".join(m.upper() for m in d0.modes_used if m != "walk") or "WALK"
            delta_summary.update(
                {
                    "has_impact": True,
                    "time_diff_mins": t_diff,
                    "fare_diff_inr": f_diff,
                    "transfer_diff": tr_diff,
                    "explanation_en": (
                        f"Closed {', '.join(delta_summary['closed_routes'] or delta_summary['closed_modes'])}. "
                        f"Re-routed via {alt_modes} ({d0.total_time_mins} mins, ₹{int(d0.total_fare_inr)}; "
                        f"{'+' if t_diff >= 0 else ''}{t_diff} mins, {'+' if f_diff >= 0 else ''}₹{int(f_diff)})."
                    ),
                    "explanation_te": (
                        f"ఎంచుకున్న మార్గం మూసివేయబడింది. {alt_modes} ద్వారా ప్రత్యామ్నాయ మార్గం "
                        f"({d0.total_time_mins} నిమి., ₹{int(d0.total_fare_inr)})."
                    ),
                    "explanation_hi": (
                        f"चुना गया मार्ग बंद है। {alt_modes} के माध्यम से वैकल्पिक मार्ग "
                        f"({d0.total_time_mins} मिनट, ₹{int(d0.total_fare_inr)})।"
                    ),
                }
            )
    elif baseline.options and not disrupted.options:
        delta_summary.update(
            {
                "has_impact": True,
                "explanation_en": "Closing the selected services leaves no connected transit path between these stops.",
                "explanation_te": "ఎంచుకున్న సేవలు మూసివేయడంతో ఈ స్టాప్‌ల మధ్య ప్రయాణ మార్గం అందుబాటులో లేదు.",
                "explanation_hi": "चयनित सेवाएं बंद होने से इन स्टॉप के बीच कोई मार्ग उपलब्ध नहीं है।",
            }
        )

    return {
        "baseline": baseline.model_dump(),
        "disrupted": disrupted.model_dump(),
        "impact": delta_summary,
        "data_disclaimer": get_settings().data_disclaimer,
    }
