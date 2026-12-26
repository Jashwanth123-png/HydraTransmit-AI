"""Database-grounded tool implementations and Trust Panel trace recorder."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.monitoring import record_rag_tool_call
from app.routing.dijkstra import plan_journey
from app.routing.fare_engine import select_fare_rule
from app.routing.graph import TransitGraph, to_stop_summary
from app.routing.models import PlanResult, PlannerPreferences
from app.security.validators import escape_search_regex


@dataclass
class TrustRecorder:
    """Captures tool invocations, timings, collections, and exact MongoDB IDs for the Trust Panel."""

    traces: list[dict[str, Any]] = field(default_factory=list)
    latest_plan: PlanResult | None = None

    def add(
        self,
        tool: str,
        args: dict[str, Any],
        latency_ms: float,
        record_ids: list[str],
        collections: list[str],
        status: str = "ok",
    ) -> None:
        unique_ids = sorted(set(record_ids))
        self.traces.append(
            {
                "tool": tool,
                "args": args,
                "latency_ms": round(latency_ms, 2),
                "record_ids": unique_ids,
                "collections": collections,
                "status": status,
            }
        )
        record_rag_tool_call(tool, status, latency_ms, len(unique_ids))


class GroundedTransitTools:
    """Exposes the 4 required tools backed strictly by MongoDB and deterministic routing."""

    def __init__(self, db: Any, recorder: TrustRecorder | None = None) -> None:
        self.db = db
        self.recorder = recorder or TrustRecorder()
        self._graph: TransitGraph | None = None

    async def _get_graph(self) -> TransitGraph:
        if self._graph is None:
            self._graph = await TransitGraph.load_from_db(self.db, city_id="all")
        return self._graph

    async def find_routes(
        self,
        from_stop: str,
        to_stop: str,
        allowed_modes: list[str] | None = None,
        max_budget: float | None = None,
        max_transfers: int | None = None,
        less_walking: bool = False,
        closed_route_ids: list[str] | None = None,
        use_smart_card: bool = False,
    ) -> dict[str, Any]:
        """Find multi-modal transit routes between two Hyderabad stops from MongoDB."""
        t0 = time.perf_counter()
        graph = await self._get_graph()

        valid_modes = [m for m in (allowed_modes or ["metro", "bus", "mmts", "train", "walk"]) if m in {"metro", "bus", "mmts", "train", "walk"}]
        if not valid_modes:
            valid_modes = ["metro", "bus", "mmts", "train", "walk"]

        prefs = PlannerPreferences(
            allowed_modes=valid_modes,  # type: ignore[arg-type]
            max_budget=max_budget,
            max_transfers=max_transfers,
            less_walking=less_walking,
            closed_route_ids=closed_route_ids or [],
            use_smart_card=use_smart_card,
        )
        result = plan_journey(graph, from_stop, to_stop, prefs)
        self.recorder.latest_plan = result

        record_ids = list(result.source_record_ids.get("all_records", []))
        if result.origin:
            record_ids.append(result.origin.stop_id)
        if result.destination:
            record_ids.append(result.destination.stop_id)

        latency_ms = (time.perf_counter() - t0) * 1000
        self.recorder.add(
            tool="find_routes",
            args={
                "from_stop": from_stop,
                "to_stop": to_stop,
                "allowed_modes": valid_modes,
                "max_budget": max_budget,
                "max_transfers": max_transfers,
                "less_walking": less_walking,
                "closed_route_ids": closed_route_ids or [],
            },
            latency_ms=latency_ms,
            record_ids=record_ids,
            collections=["stops", "routes", "schedules", "fares", "transfers"],
            status=result.status,
        )

        # Compact grounded payload for LLM consumption (preventing token bloat while preserving exact numbers)
        compact_options = []
        for opt in result.options:
            compact_options.append(
                {
                    "option_id": opt.option_id,
                    "picks": opt.picks,
                    "total_time_mins": opt.total_time_mins,
                    "total_fare_inr": opt.total_fare_inr,
                    "transfers": opt.transfers,
                    "total_walk_mins": opt.total_walk_mins,
                    "boarding_stop": opt.boarding_stop.name,
                    "interchange_stops": [s.name for s in opt.interchange_stops],
                    "destination_stop": opt.destination_stop.name,
                    "matches_preferences": opt.matches_preferences,
                    "violated_constraints": opt.violated_constraints,
                    "legs": [
                        {
                            "mode": lg.mode,
                            "route_name": lg.route_name,
                            "from": lg.from_stop.name,
                            "to": lg.to_stop.name,
                            "stops_count": lg.stop_count,
                            "ride_mins": lg.ride_mins,
                            "wait_mins": lg.wait_mins,
                            "walk_mins": lg.walk_mins,
                            "fare_inr": lg.fare_inr,
                        }
                        for lg in opt.legs
                    ],
                }
            )

        return {
            "status": result.status,
            "data_disclaimer": result.data_disclaimer,
            "origin": result.origin.model_dump() if result.origin else None,
            "destination": result.destination.model_dump() if result.destination else None,
            "preferred_unavailable": result.preferred_unavailable,
            "unavailable_reason": result.unavailable_reason,
            "message": result.message,
            "suggestions": {
                k: [s.name for s in v] for k, v in result.suggestions.items() if v
            },
            "picks": {k: v.model_dump() for k, v in result.picks.items()},
            "options": compact_options,
        }

    async def get_fare(
        self,
        mode: str,
        stops_count: int = 3,
        route_id: str | None = None,
        use_smart_card: bool = False,
    ) -> dict[str, Any]:
        """Look up exact fare slabs from MongoDB fares collection."""
        t0 = time.perf_counter()
        norm_mode = mode.strip().lower()
        if norm_mode not in {"metro", "bus", "mmts", "train", "walk"}:
            self.recorder.add(
                tool="get_fare",
                args={"mode": mode, "stops_count": stops_count},
                latency_ms=(time.perf_counter() - t0) * 1000,
                record_ids=[],
                collections=["fares"],
                status="invalid_mode",
            )
            return {"error": f"Unsupported mode '{mode}'. Supported modes: metro, bus, mmts, train, walk."}

        fares = await self.db["fares"].find({}, {"_id": 0}).to_list(length=100)
        rule = select_fare_rule(fares, norm_mode, route_id, city_id="hyderabad")
        if rule is None:
            self.recorder.add(
                tool="get_fare",
                args={"mode": norm_mode, "stops_count": stops_count, "route_id": route_id},
                latency_ms=(time.perf_counter() - t0) * 1000,
                record_ids=[],
                collections=["fares"],
                status="not_found",
            )
            return {"error": f"No fare rule found in database for mode={norm_mode}."}

        slabs = rule["slabs"]
        base_fare = float(slabs[-1]["fare"])
        for slab in slabs:
            if slab["min_units"] <= stops_count <= slab["max_units"]:
                base_fare = float(slab["fare"])
                break

        discount_pct = float(rule.get("smart_card_discount_pct", 0.0))
        final_fare = round(base_fare * (1.0 - discount_pct / 100.0)) if use_smart_card and discount_pct > 0 else base_fare

        self.recorder.add(
            tool="get_fare",
            args={"mode": norm_mode, "stops_count": stops_count, "route_id": route_id, "use_smart_card": use_smart_card},
            latency_ms=(time.perf_counter() - t0) * 1000,
            record_ids=[rule["fare_id"]],
            collections=["fares"],
            status="ok",
        )
        return {
            "fare_id": rule["fare_id"],
            "mode": norm_mode,
            "route_id": route_id,
            "stops_count": stops_count,
            "currency": rule.get("currency", "INR"),
            "base_fare_inr": base_fare,
            "final_fare_inr": float(final_fare),
            "smart_card_discount_pct": discount_pct if use_smart_card else 0,
            "slabs": slabs,
            "notes": rule.get("notes", ""),
            "data_disclaimer": "sample data - verify before travel",
        }

    async def get_stop_info(self, query: str) -> dict[str, Any]:
        """Look up stop metadata, serving routes, landmarks, and pedestrian transfers."""
        t0 = time.perf_counter()
        graph = await self._get_graph()
        stop_doc, suggestions = graph.resolve_stop(query)

        if stop_doc is None:
            pattern = escape_search_regex(query)
            matches = (
                await self.db["stops"]
                .find(
                    {
                        "$or": [
                            {"name": {"$regex": pattern, "$options": "i"}},
                            {"name_te": {"$regex": pattern, "$options": "i"}},
                            {"name_hi": {"$regex": pattern, "$options": "i"}},
                            {"aliases": {"$regex": pattern, "$options": "i"}},
                        ],
                    },
                    {"_id": 0},
                )
                .limit(5)
                .to_list(length=5)
            )
            if len(matches) == 1:
                stop_doc = matches[0]
            else:
                sug_list = [to_stop_summary(m).model_dump() for m in matches] or [s.model_dump() for s in suggestions]
                self.recorder.add(
                    tool="get_stop_info",
                    args={"query": query},
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    record_ids=[s["stop_id"] for s in sug_list],
                    collections=["stops"],
                    status="not_found_or_ambiguous",
                )
                return {
                    "found": False,
                    "query": query,
                    "suggestions": sug_list,
                    "message": f"No exact stop found for '{query}'.",
                }

        sid = stop_doc["stop_id"]
        routes = await self.db["routes"].find(
            {"stop_ids": sid},
            {"_id": 0, "route_id": 1, "name": 1, "mode": 1, "line_code": 1, "active": 1},
        ).to_list(length=30)
        transfers = await self.db["transfers"].find(
            {"$or": [{"from_stop_id": sid}, {"to_stop_id": sid}]},
            {"_id": 0},
        ).to_list(length=20)

        rec_ids = [sid, *[r["route_id"] for r in routes], *[tr["transfer_id"] for tr in transfers]]
        self.recorder.add(
            tool="get_stop_info",
            args={"query": query},
            latency_ms=(time.perf_counter() - t0) * 1000,
            record_ids=rec_ids,
            collections=["stops", "routes", "transfers"],
            status="ok",
        )
        return {
            "found": True,
            "stop": to_stop_summary(stop_doc).model_dump(),
            "zone": stop_doc.get("zone", ""),
            "accessible": stop_doc.get("accessible", True),
            "routes": routes,
            "transfers": transfers,
            "data_disclaimer": "sample data - verify before travel",
        }

    async def get_ticketing(self, mode: str | None = None) -> dict[str, Any]:
        """Fetch official-style sample ticketing procedures from MongoDB ticketing_info."""
        t0 = time.perf_counter()
        query: dict[str, Any] = {}
        norm_mode = mode.strip().lower() if mode else None
        if norm_mode in {"metro", "bus", "mmts", "train"}:
            query["mode"] = norm_mode

        docs = await self.db["ticketing_info"].find(query, {"_id": 0}).to_list(length=10)
        self.recorder.add(
            tool="get_ticketing",
            args={"mode": norm_mode or "all"},
            latency_ms=(time.perf_counter() - t0) * 1000,
            record_ids=[d["ticket_info_id"] for d in docs],
            collections=["ticketing_info"],
            status="ok",
        )
        return {
            "ticketing": docs,
            "count": len(docs),
            "data_disclaimer": "sample data - verify before travel",
        }
