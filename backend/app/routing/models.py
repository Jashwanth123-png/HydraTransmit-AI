"""Data models for deterministic transit routing, fares, and curated picks."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


TransitMode = Literal["metro", "bus", "mmts", "train", "walk"]


class PlannerPreferences(BaseModel):
    """User preferences and optional live disruption exclusions."""

    allowed_modes: list[TransitMode] = Field(default_factory=lambda: ["metro", "bus", "mmts", "train", "walk"])
    max_budget: float | None = Field(default=None, ge=0)
    less_walking: bool = False
    max_transfers: int | None = Field(default=None, ge=0, le=5)
    closed_route_ids: list[str] = Field(default_factory=list)
    closed_modes: list[TransitMode] = Field(default_factory=list)
    use_smart_card: bool = False
    departure_time: str | None = None


class StopSummary(BaseModel):
    stop_id: str
    name: str
    name_te: str = ""
    name_hi: str = ""
    lat: float
    lng: float
    modes: list[str] = Field(default_factory=list)
    landmark: str = ""
    is_interchange: bool = False


class LegSegment(BaseModel):
    leg_index: int
    mode: TransitMode
    route_id: str | None = None
    route_city_id: str = "hyderabad"
    route_name: str
    route_name_te: str = ""
    route_name_hi: str = ""
    line_code: str = ""
    color: str = "#64748B"
    from_stop: StopSummary
    to_stop: StopSummary
    intermediate_stops: list[StopSummary] = Field(default_factory=list)
    stop_count: int = 0
    ride_mins: int = 0
    wait_mins: int = 0
    walk_mins: int = 0
    distance_m: int = 0
    fare_inr: float = 0.0
    fare_note: str = ""
    is_transfer_walk: bool = False
    is_paid_area_interchange: bool = False
    instruction_en: str = ""
    instruction_te: str = ""
    instruction_hi: str = ""


class PickSummary(BaseModel):
    pick_type: Literal["fastest", "cheapest", "fewest_transfers", "balanced"]
    option_id: str
    label_en: str
    label_te: str
    label_hi: str
    why_en: str
    why_te: str
    why_hi: str


class RouteOption(BaseModel):
    option_id: str
    legs: list[LegSegment]
    total_time_mins: int
    total_ride_mins: int
    total_wait_mins: int
    total_walk_mins: int
    total_fare_inr: float
    transfers: int
    modes_used: list[str]
    route_ids_used: list[str]
    stop_ids_used: list[str]
    boarding_stop: StopSummary
    interchange_stops: list[StopSummary] = Field(default_factory=list)
    destination_stop: StopSummary
    picks: list[str] = Field(default_factory=list)
    matches_preferences: bool = True
    violated_constraints: list[str] = Field(default_factory=list)
    source_record_ids: list[str] = Field(default_factory=list)


class PlanResult(BaseModel):
    status: Literal["ok", "fallback_ok", "same_stop", "unknown_stop", "no_route"]
    city_id: str = "hyderabad"
    data_disclaimer: str = "sample data - verify before travel"
    origin: StopSummary | None = None
    destination: StopSummary | None = None
    options: list[RouteOption] = Field(default_factory=list)
    picks: dict[str, PickSummary] = Field(default_factory=dict)
    preferred_unavailable: bool = False
    unavailable_reason: dict[str, str] | None = None
    message: dict[str, str] = Field(default_factory=dict)
    suggestions: dict[str, list[StopSummary]] = Field(default_factory=dict)
    source_record_ids: dict[str, list[str]] = Field(default_factory=dict)
