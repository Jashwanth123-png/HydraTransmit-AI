"""Transit graph loader and multilingual stop resolver backed by MongoDB."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from typing import Any

from app.routing.models import StopSummary

_GRAPH_CACHE: dict[tuple[int, str], tuple[float, "TransitGraph"]] = {}
_GRAPH_CACHE_TTL_SECS = 60.0


def invalidate_graph_cache() -> None:
    """Clear cached TransitGraph instances (call after admin CRUD or reseed)."""
    _GRAPH_CACHE.clear()


def _normalize_text(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\u0900-\u097f\u0c00-\u0c7f]+", " ", value.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def _edit_distance(a: str, b: str) -> int:
    """Compute Levenshtein edit distance for typo-tolerant stop resolution."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))))


def to_stop_summary(doc: dict[str, Any]) -> StopSummary:
    coords = doc["location"]["coordinates"]
    return StopSummary(
        stop_id=doc["stop_id"],
        name=doc["name"],
        name_te=doc.get("name_te", ""),
        name_hi=doc.get("name_hi", ""),
        lat=float(coords[1]),
        lng=float(coords[0]),
        modes=list(doc.get("modes", [])),
        landmark=doc.get("landmark", ""),
        is_interchange=bool(doc.get("is_interchange", False)),
    )


@dataclass
class GraphEdge:
    kind: str  # "ride" | "walk"
    from_stop_id: str
    to_stop_id: str
    route_id: str | None
    mode: str
    ride_mins: int
    walk_mins: int
    distance_m: int
    headway_mins: int = 0
    transfer_id: str | None = None
    is_paid_area_interchange: bool = False


@dataclass
class TransitGraph:
    city_id: str
    data_disclaimer: str
    stops_by_id: dict[str, dict[str, Any]]
    routes_by_id: dict[str, dict[str, Any]]
    schedules_by_route: dict[str, dict[str, Any]]
    fares: list[dict[str, Any]]
    transfers: list[dict[str, Any]]
    adj: dict[str, list[GraphEdge]] = field(default_factory=dict)

    @classmethod
    async def load_from_db(cls, db: Any, city_id: str = "all", use_cache: bool = True) -> TransitGraph:
        """Load transit network collections from MongoDB AsyncDatabase (all-India or single city)."""
        cache_key = (id(db), city_id)
        now = time.monotonic()
        if use_cache and cache_key in _GRAPH_CACHE:
            ts, cached_graph = _GRAPH_CACHE[cache_key]
            if now - ts < _GRAPH_CACHE_TTL_SECS:
                return cached_graph

        load_all = city_id in {"all", "india_all", "*"}
        city_filter: dict[str, Any] = {} if load_all else {"city_id": city_id}
        city_doc = await db["cities"].find_one({"city_id": "hyderabad" if load_all else city_id})
        disclaimer = city_doc.get("data_disclaimer", "sample data - verify before travel") if city_doc else "sample data - verify before travel"

        stops_docs = await db["stops"].find(city_filter).to_list(length=1000)
        routes_docs = await db["routes"].find({**city_filter, "active": True}).to_list(length=500)
        schedules_docs = await db["schedules"].find(city_filter).to_list(length=500)
        fares_docs = await db["fares"].find(city_filter).to_list(length=200)
        transfers_docs = await db["transfers"].find(city_filter).to_list(length=1000)

        stops_by_id = {s["stop_id"]: s for s in stops_docs}
        routes_by_id = {r["route_id"]: r for r in routes_docs}
        schedules_by_route = {s["route_id"]: s for s in schedules_docs}

        adj: dict[str, list[GraphEdge]] = {sid: [] for sid in stops_by_id}

        for route in routes_docs:
            rid = route["route_id"]
            sch = schedules_by_route.get(rid)
            if not sch:
                continue
            stop_ids = route["stop_ids"]
            seg_times = sch["segment_times_mins"]
            headway = int(sch.get("headway_mins", 10))
            mode = route["mode"]

            for idx in range(len(stop_ids) - 1):
                u = stop_ids[idx]
                v = stop_ids[idx + 1]
                if u not in stops_by_id or v not in stops_by_id:
                    continue
                u_coords = stops_by_id[u]["location"]["coordinates"]
                v_coords = stops_by_id[v]["location"]["coordinates"]
                dist_m = haversine_m(u_coords[1], u_coords[0], v_coords[1], v_coords[0])
                dur = int(seg_times[idx])

                adj[u].append(
                    GraphEdge(
                        kind="ride",
                        from_stop_id=u,
                        to_stop_id=v,
                        route_id=rid,
                        mode=mode,
                        ride_mins=dur,
                        walk_mins=0,
                        distance_m=dist_m,
                        headway_mins=headway,
                    )
                )
                if route.get("bidirectional", True):
                    adj[v].append(
                        GraphEdge(
                            kind="ride",
                            from_stop_id=v,
                            to_stop_id=u,
                            route_id=rid,
                            mode=mode,
                            ride_mins=dur,
                            walk_mins=0,
                            distance_m=dist_m,
                            headway_mins=headway,
                        )
                    )

        for tr in transfers_docs:
            u = tr["from_stop_id"]
            v = tr["to_stop_id"]
            if u not in stops_by_id or v not in stops_by_id:
                continue
            edge = GraphEdge(
                kind="walk",
                from_stop_id=u,
                to_stop_id=v,
                route_id=None,
                mode="walk",
                ride_mins=0,
                walk_mins=int(tr["walk_mins"]),
                distance_m=int(tr["distance_m"]),
                transfer_id=tr["transfer_id"],
                is_paid_area_interchange=bool(tr.get("is_paid_area_interchange", False)),
            )
            adj[u].append(edge)
            if tr.get("bidirectional", True):
                adj[v].append(
                    GraphEdge(
                        kind="walk",
                        from_stop_id=v,
                        to_stop_id=u,
                        route_id=None,
                        mode="walk",
                        ride_mins=0,
                        walk_mins=int(tr["walk_mins"]),
                        distance_m=int(tr["distance_m"]),
                        transfer_id=tr["transfer_id"],
                        is_paid_area_interchange=bool(tr.get("is_paid_area_interchange", False)),
                    )
                )

        graph = cls(
            city_id=city_id,
            data_disclaimer=disclaimer,
            stops_by_id=stops_by_id,
            routes_by_id=routes_by_id,
            schedules_by_route=schedules_by_route,
            fares=fares_docs,
            transfers=transfers_docs,
            adj=adj,
        )
        if use_cache:
            _GRAPH_CACHE[cache_key] = (now, graph)
        return graph

    def resolve_stop(self, query: str) -> tuple[dict[str, Any] | None, list[StopSummary]]:
        """Resolve a stop ID, name (EN/TE/HI), or alias cleanly without hallucination."""
        raw = query.strip()
        if not raw:
            return None, []

        if raw in self.stops_by_id:
            return self.stops_by_id[raw], []

        # Coordinate pin resolution anywhere in India (e.g. "17.445, 78.382" or "Pin (17.445, 78.382)")
        coord_match = re.fullmatch(
            r"(?:pin\s*\(?\s*)?(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?",
            raw.lower(),
        )
        if coord_match and self.stops_by_id:
            lat = float(coord_match.group(1))
            lng = float(coord_match.group(2))
            if 5.0 <= lat <= 39.0 and 66.0 <= lng <= 99.0:
                closest_doc = min(
                    self.stops_by_id.values(),
                    key=lambda d: haversine_m(
                        lat,
                        lng,
                        float(d["location"]["coordinates"][1]),
                        float(d["location"]["coordinates"][0]),
                    ),
                )
                return closest_doc, []

        norm_q = _normalize_text(raw)
        if not norm_q:
            return None, []

        # Pass 1: exact normalized match on name, localized names, or aliases
        for doc in self.stops_by_id.values():
            candidates = [
                doc.get("name", ""),
                doc.get("name_te", ""),
                doc.get("name_hi", ""),
                *doc.get("aliases", []),
            ]
            for cand in candidates:
                if _normalize_text(cand) == norm_q:
                    return doc, []

        # Pass 2: unique prefix, substring, or typo-tolerant Levenshtein match
        scored: list[tuple[int, dict[str, Any]]] = []
        q_tokens = set(norm_q.split())
        for doc in self.stops_by_id.values():
            candidates = [
                doc.get("name", ""),
                doc.get("name_te", ""),
                doc.get("name_hi", ""),
                *doc.get("aliases", []),
            ]
            best_score = 0
            for cand in candidates:
                nc = _normalize_text(cand)
                if not nc:
                    continue
                if nc.startswith(norm_q) or norm_q.startswith(nc):
                    best_score = max(best_score, 90)
                elif norm_q in nc:
                    best_score = max(best_score, 75)
                else:
                    if len(norm_q) >= 4 and len(nc) >= 4:
                        max_edits = 2 if len(norm_q) >= 6 else 1
                        dist = _edit_distance(norm_q, nc)
                        if dist <= max_edits:
                            best_score = max(best_score, 85 - dist * 5)
                    c_tokens = set(nc.split())
                    overlap = len(q_tokens & c_tokens)
                    if overlap > 0:
                        score = int(60 * overlap / max(len(q_tokens), len(c_tokens)))
                        best_score = max(best_score, score)
            if best_score >= 45:
                scored.append((best_score, doc))

        scored.sort(key=lambda item: (-item[0], item[1]["name"]))
        if scored:
            top_score, top_doc = scored[0]
            if top_score >= 75 and (len(scored) == 1 or top_score > scored[1][0]):
                return top_doc, []
            return None, [to_stop_summary(d) for _, d in scored[:4]]

        return None, []
