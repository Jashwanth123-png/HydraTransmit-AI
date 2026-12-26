"""State-space multi-objective Dijkstra + diversified k-shortest transit path planner."""

from __future__ import annotations

import heapq
from typing import Any

from app.routing.fare_engine import compute_legs_fare
from app.routing.graph import GraphEdge, TransitGraph, to_stop_summary
from app.routing.models import LegSegment, PlanResult, PlannerPreferences, RouteOption
from app.routing.picks import select_curated_picks


def _wait_for_edge(edge: GraphEdge) -> int:
    return max(2, round(edge.headway_mins / 2)) if edge.headway_mins > 0 else 2


def _search_single_path(
    graph: TransitGraph,
    origin_id: str,
    dest_id: str,
    allowed_modes: set[str],
    closed_route_ids: set[str],
    objective: str,
    less_walking: bool,
    penalized_routes: set[str] | None = None,
    excluded_routes: set[str] | None = None,
) -> list[GraphEdge] | None:
    """
    Run state-space Dijkstra over (stop_id, current_route_id).

    objectives: "time", "cost", "transfers", "balanced"
    """
    penalized = penalized_routes or set()
    excluded = excluded_routes or set()

    # State: (stop_id, current_route_id)
    start_state = (origin_id, None)
    best_score: dict[tuple[str, str | None], float] = {start_state: 0.0}
    parent: dict[tuple[str, str | None], tuple[tuple[str, str | None] | None, GraphEdge | None]] = {
        start_state: (None, None)
    }
    # Track visited transit modes/routes slightly via simple loop avoidance on stops
    pq: list[tuple[float, int, tuple[str, str | None]]] = [(0.0, 0, start_state)]
    counter = 0

    while pq:
        score, _, state = heapq.heappop(pq)
        if score > best_score.get(state, float("inf")):
            continue
        curr_stop, curr_route = state
        if curr_stop == dest_id:
            # Reconstruct edges
            edges: list[GraphEdge] = []
            cursor: tuple[str, str | None] | None = state
            while cursor is not None:
                prev_state, edge = parent[cursor]
                if edge is not None:
                    edges.append(edge)
                cursor = prev_state
            edges.reverse()
            return edges

        for edge in graph.adj.get(curr_stop, []):
            if edge.kind == "walk":
                if "walk" not in allowed_modes:
                    continue
                next_route = None
                wait = 0
                is_transfer = False
                # Avoid pointless walk back-and-forth
                prev_s, prev_e = parent[state]
                if prev_e and prev_e.kind == "walk" and prev_e.from_stop_id == edge.to_stop_id:
                    continue
            else:
                if edge.mode not in allowed_modes:
                    continue
                if edge.route_id in closed_route_ids or edge.route_id in excluded:
                    continue
                next_route = edge.route_id
                is_boarding = curr_route != edge.route_id
                wait = _wait_for_edge(edge) if is_boarding else 0
                # Vehicle transfer occurs if we were already on a different transit route OR alighted earlier
                # Count actual transfer penalty in graph heuristic whenever switching route_id after riding
                is_transfer = is_boarding and (curr_route is not None)

            # Weight calculation per objective
            time_cost = float(edge.ride_mins + wait + edge.walk_mins)
            walk_mult = 3.5 if less_walking else 1.4
            route_penalty = 85.0 if (edge.route_id and edge.route_id in penalized) else 0.0

            # Approximate marginal fare inside search for cost-minimizing pass
            if edge.kind == "walk":
                fare_proxy = 0.0
            elif edge.route_id and "PUSHPAK" in edge.route_id:
                fare_proxy = 250.0 if curr_route != edge.route_id else 0.0
            elif edge.mode == "mmts":
                fare_proxy = 5.0 if curr_route != edge.route_id else 1.0
            elif edge.mode == "train":
                fare_proxy = 450.0 if curr_route != edge.route_id else 350.0
            elif edge.mode == "bus":
                r_city = graph.routes_by_id[edge.route_id].get("city_id", "hyderabad") if edge.route_id in graph.routes_by_id else "hyderabad"
                if r_city == "india":
                    fare_proxy = 650.0 if curr_route != edge.route_id else 450.0
                else:
                    fare_proxy = 10.0 if curr_route != edge.route_id else 3.0
            else:  # metro
                curr_mode = graph.routes_by_id[curr_route]["mode"] if curr_route and curr_route in graph.routes_by_id else None
                fare_proxy = (10.0 if curr_mode != "metro" else 0.0) + 3.5

            if objective == "time":
                step_cost = time_cost + edge.walk_mins * (walk_mult - 1.0) + (6.0 if is_transfer else 0.0)
            elif objective == "cost":
                step_cost = fare_proxy * 12.0 + 0.35 * time_cost + (15.0 if is_transfer else 0.0)
            elif objective == "transfers":
                is_new_boarding = edge.kind == "ride" and curr_route != edge.route_id
                step_cost = (300.0 if is_new_boarding else 0.0) + time_cost + edge.walk_mins * 0.5
            else:  # balanced
                step_cost = time_cost + fare_proxy * 1.1 + edge.walk_mins * walk_mult + (14.0 if is_transfer else 0.0)

            step_cost += route_penalty
            next_state = (edge.to_stop_id, next_route)
            new_score = score + step_cost

            if new_score < best_score.get(next_state, float("inf")):
                best_score[next_state] = new_score
                parent[next_state] = (state, edge)
                counter += 1
                heapq.heappush(pq, (new_score, counter, next_state))

    return None


def _build_leg_instructions(leg: LegSegment) -> None:
    """Populate simple, clear step-by-step instructions in EN, TE, and HI."""
    from_en, to_en = leg.from_stop.name, leg.to_stop.name
    from_te = leg.from_stop.name_te or from_en
    to_te = leg.to_stop.name_te or to_en
    from_hi = leg.from_stop.name_hi or from_en
    to_hi = leg.to_stop.name_hi or to_en

    if leg.mode == "walk":
        leg.instruction_en = (
            f"Walk {leg.walk_mins} min ({leg.distance_m}m) from {from_en} to {to_en}."
        )
        leg.instruction_te = (
            f"{from_te} నుండి {to_te} కు {leg.walk_mins} నిమిషాలు ({leg.distance_m}మీ.) నడవండి."
        )
        leg.instruction_hi = (
            f"{from_hi} से {to_hi} तक {leg.walk_mins} मिनट ({leg.distance_m} मीटर) पैदल चलें।"
        )
        return

    mode_en = {"metro": "Metro", "bus": "Bus", "mmts": "MMTS Train", "train": "Express Train"}[leg.mode]
    mode_te = {"metro": "మెట్రో", "bus": "బస్సు", "mmts": "MMTS రైలు", "train": "ఎక్స్‌ప్రెస్ రైలు"}[leg.mode]
    mode_hi = {"metro": "मेट्रो", "bus": "बस", "mmts": "MMTS ट्रेन", "train": "एक्सप्रेस ट्रेन"}[leg.mode]
    r_en = leg.route_name
    r_te = leg.route_name_te or r_en
    r_hi = leg.route_name_hi or r_en

    leg.instruction_en = (
        f"Board {r_en} ({mode_en}) at {from_en}, ride {leg.stop_count} stop"
        f"{'s' if leg.stop_count != 1 else ''} (~{leg.ride_mins} min) and alight at {to_en}."
    )
    leg.instruction_te = (
        f"{from_te} వద్ద {r_te} ({mode_te}) ఎక్కి, {leg.stop_count} స్టాప్‌లు "
        f"(~{leg.ride_mins} నిమి.) ప్రయాణించి {to_te} వద్ద దిగండి."
    )
    leg.instruction_hi = (
        f"{from_hi} पर {r_hi} ({mode_hi}) में बैठें, {leg.stop_count} स्टॉप "
        f"(~{leg.ride_mins} मिनट) सफर कर {to_hi} पर उतरें।"
    )


def _edges_to_route_option(
    graph: TransitGraph,
    edges: list[GraphEdge],
    option_idx: int,
    prefs: PlannerPreferences,
) -> RouteOption:
    """Group consecutive same-route edges into LegSegments and compute exact DB fares."""
    legs: list[LegSegment] = []
    source_ids: set[str] = set()

    i = 0
    leg_index = 1
    while i < len(edges):
        e0 = edges[i]
        if e0.kind == "walk":
            from_doc = graph.stops_by_id[e0.from_stop_id]
            to_doc = graph.stops_by_id[e0.to_stop_id]
            if e0.transfer_id:
                source_ids.add(e0.transfer_id)
            source_ids.update([e0.from_stop_id, e0.to_stop_id])
            leg = LegSegment(
                leg_index=leg_index,
                mode="walk",
                route_id=e0.transfer_id,
                route_name="Pedestrian Transfer",
                route_name_te="నడక మార్గం",
                route_name_hi="पैदल रास्ता",
                line_code="WALK",
                color="#64748B",
                from_stop=to_stop_summary(from_doc),
                to_stop=to_stop_summary(to_doc),
                intermediate_stops=[to_stop_summary(from_doc), to_stop_summary(to_doc)],
                stop_count=0,
                ride_mins=0,
                wait_mins=0,
                walk_mins=e0.walk_mins,
                distance_m=e0.distance_m,
                is_transfer_walk=True,
                is_paid_area_interchange=e0.is_paid_area_interchange,
            )
            _build_leg_instructions(leg)
            legs.append(leg)
            leg_index += 1
            i += 1
            continue

        # Group contiguous edges of the same route_id
        rid = e0.route_id or ""
        route_doc = graph.routes_by_id[rid]
        sch_doc = graph.schedules_by_route.get(rid)
        source_ids.add(rid)
        if sch_doc:
            source_ids.add(sch_doc["schedule_id"])

        stop_seq = [e0.from_stop_id]
        ride_sum = 0
        dist_sum = 0
        j = i
        while j < len(edges) and edges[j].kind == "ride" and edges[j].route_id == rid:
            stop_seq.append(edges[j].to_stop_id)
            ride_sum += edges[j].ride_mins
            dist_sum += edges[j].distance_m
            j += 1

        # Avoid duplicate stop cycle if path walked backward onto same route
        source_ids.update(stop_seq)
        from_doc = graph.stops_by_id[stop_seq[0]]
        to_doc = graph.stops_by_id[stop_seq[-1]]
        intermediate = [to_stop_summary(graph.stops_by_id[sid]) for sid in stop_seq]
        wait = _wait_for_edge(e0)

        leg = LegSegment(
            leg_index=leg_index,
            mode=e0.mode,  # type: ignore[arg-type]
            route_id=rid,
            route_city_id=route_doc.get("city_id", "hyderabad"),
            route_name=route_doc["name"],
            route_name_te=route_doc.get("name_te", ""),
            route_name_hi=route_doc.get("name_hi", ""),
            line_code=route_doc.get("line_code", ""),
            color=route_doc.get("color", "#2563EB"),
            from_stop=to_stop_summary(from_doc),
            to_stop=to_stop_summary(to_doc),
            intermediate_stops=intermediate,
            stop_count=len(stop_seq) - 1,
            ride_mins=ride_sum,
            wait_mins=wait,
            walk_mins=0,
            distance_m=dist_sum,
            is_transfer_walk=False,
            is_paid_area_interchange=False,
        )
        _build_leg_instructions(leg)
        legs.append(leg)
        leg_index += 1
        i = j

    # Annotate explicit paid-area Metro-to-Metro interchanges (insert 2-min internal walk note in interchange)
    # and ensure consecutive Metro legs are marked smoothly
    transit_legs = [lg for lg in legs if lg.mode != "walk"]
    transfers = max(0, len(transit_legs) - 1)

    total_fare, fare_ids = compute_legs_fare(legs, graph.fares, use_smart_card=prefs.use_smart_card)
    source_ids.update(fare_ids)

    total_ride = sum(lg.ride_mins for lg in legs)
    total_wait = sum(lg.wait_mins for lg in legs)
    total_walk = sum(lg.walk_mins for lg in legs)
    # Add 2 mins internal station change time per same-stop interchange
    internal_interchange_mins = 0
    interchange_stops = []
    seen_interchange_ids: set[str] = set()
    for idx in range(len(legs) - 1):
        curr_leg, next_leg = legs[idx], legs[idx + 1]
        if curr_leg.mode != "walk" and next_leg.mode != "walk":
            internal_interchange_mins += 2
            sid = curr_leg.to_stop.stop_id
            if sid not in seen_interchange_ids:
                seen_interchange_ids.add(sid)
                interchange_stops.append(curr_leg.to_stop)
        elif curr_leg.mode == "walk":
            if idx > 0 and idx + 1 < len(legs):
                for s in (curr_leg.from_stop, curr_leg.to_stop):
                    if s.stop_id not in seen_interchange_ids:
                        seen_interchange_ids.add(s.stop_id)
                        interchange_stops.append(s)

    total_time = total_ride + total_wait + total_walk + internal_interchange_mins
    modes_used = list(dict.fromkeys(lg.mode for lg in legs))
    route_ids_used = [lg.route_id for lg in legs if lg.route_id]
    stop_ids_used = []
    for lg in legs:
        for s in lg.intermediate_stops:
            if not stop_ids_used or stop_ids_used[-1] != s.stop_id:
                stop_ids_used.append(s.stop_id)

    boarding_stop = transit_legs[0].from_stop if transit_legs else legs[0].from_stop
    dest_stop = legs[-1].to_stop

    # Check preference compliance
    violated: list[str] = []
    allowed_set = set(prefs.allowed_modes) - set(prefs.closed_modes)
    for m in modes_used:
        if m not in allowed_set:
            violated.append(f"uses_excluded_mode:{m}")
    if prefs.max_budget is not None and total_fare > prefs.max_budget:
        violated.append(f"exceeds_budget:Rs{int(total_fare)}>Rs{int(prefs.max_budget)}")
    if prefs.max_transfers is not None and transfers > prefs.max_transfers:
        violated.append(f"exceeds_max_transfers:{transfers}>{prefs.max_transfers}")
    if prefs.less_walking and total_walk > 8:
        violated.append(f"high_walking:{total_walk}min")

    return RouteOption(
        option_id=f"OPT_{option_idx}",
        legs=legs,
        total_time_mins=total_time,
        total_ride_mins=total_ride,
        total_wait_mins=total_wait,
        total_walk_mins=total_walk,
        total_fare_inr=total_fare,
        transfers=transfers,
        modes_used=modes_used,
        route_ids_used=route_ids_used,
        stop_ids_used=stop_ids_used,
        boarding_stop=boarding_stop,
        interchange_stops=interchange_stops,
        destination_stop=dest_stop,
        matches_preferences=len(violated) == 0,
        violated_constraints=violated,
        source_record_ids=sorted(source_ids),
    )


def _discover_candidate_options(
    graph: TransitGraph,
    origin_id: str,
    dest_id: str,
    allowed_modes: set[str],
    closed_route_ids: set[str],
    prefs: PlannerPreferences,
) -> list[RouteOption]:
    """Run multi-objective and route-diversified Dijkstra passes to collect distinct alternatives."""
    raw_paths: list[list[GraphEdge]] = []
    seen_signatures: set[tuple[tuple[str | None, str, str], ...]] = set()

    def _add_if_new(edges: list[GraphEdge] | None) -> None:
        if not edges:
            return
        # Collapse signature by consecutive routes
        option = _edges_to_route_option(graph, edges, len(raw_paths) + 1, prefs)
        # Skip routes with trivial stop revisits
        if len(option.stop_ids_used) != len(set(option.stop_ids_used)):
            return
        sig = tuple((lg.route_id, lg.from_stop.stop_id, lg.to_stop.stop_id) for lg in option.legs)
        if sig not in seen_signatures:
            seen_signatures.add(sig)
            raw_paths.append(edges)

    # 1. Core objective passes
    for obj in ("time", "cost", "transfers", "balanced"):
        _add_if_new(
            _search_single_path(
                graph, origin_id, dest_id, allowed_modes, closed_route_ids, obj, prefs.less_walking
            )
        )

    # 2. Diversified passes: penalize and exclude primary routes from first passes to uncover alternatives
    initial_options = [_edges_to_route_option(graph, p, i + 1, prefs) for i, p in enumerate(raw_paths)]
    used_transit_routes = {
        rid for opt in initial_options for rid in opt.route_ids_used if rid in graph.routes_by_id
    }
    for rid in sorted(used_transit_routes):
        _add_if_new(
            _search_single_path(
                graph,
                origin_id,
                dest_id,
                allowed_modes,
                closed_route_ids,
                "balanced",
                prefs.less_walking,
                penalized_routes={rid},
            )
        )
        _add_if_new(
            _search_single_path(
                graph,
                origin_id,
                dest_id,
                allowed_modes,
                closed_route_ids,
                "time",
                prefs.less_walking,
                excluded_routes={rid},
            )
        )

    # 3. Mode-family contrast (surface-only Bus/MMTS when Metro is allowed)
    if "metro" in allowed_modes and len(allowed_modes - {"metro", "walk"}) > 0:
        surface_modes = allowed_modes - {"metro"}
        for obj in ("cost", "time"):
            _add_if_new(
                _search_single_path(
                    graph, origin_id, dest_id, surface_modes, closed_route_ids, obj, prefs.less_walking
                )
            )

    options = [_edges_to_route_option(graph, p, idx + 1, prefs) for idx, p in enumerate(raw_paths)]
    return options


def plan_journey(
    graph: TransitGraph,
    origin_query: str,
    dest_query: str,
    prefs: PlannerPreferences | None = None,
) -> PlanResult:
    """Plan deterministic multi-modal journeys between two stops with curated picks & fallbacks."""
    resolved_prefs = prefs or PlannerPreferences()

    origin_doc, origin_suggestions = graph.resolve_stop(origin_query)
    dest_doc, dest_suggestions = graph.resolve_stop(dest_query)

    if origin_doc is None or dest_doc is None:
        missing = []
        if origin_doc is None:
            missing.append(f"origin '{origin_query}'")
        if dest_doc is None:
            missing.append(f"destination '{dest_query}'")
        missing_str = " and ".join(missing)
        return PlanResult(
            status="unknown_stop",
            city_id=graph.city_id,
            data_disclaimer=graph.data_disclaimer,
            origin=to_stop_summary(origin_doc) if origin_doc else None,
            destination=to_stop_summary(dest_doc) if dest_doc else None,
            suggestions={"origin": origin_suggestions, "destination": dest_suggestions},
            message={
                "en": f"Could not find {missing_str} in the India & Hyderabad transit network. Choose a suggestion or click Pin Origin / Pin Destination on the map to route from or to any location in India.",
                "te": f"భారత్ & హైదరాబాద్ రవాణా నెట్‌వర్క్‌లో {missing_str} దొరకలేదు. జాబితా నుండి ఎంచుకోండి లేదా మ్యాప్‌లో Pin Origin / Pin Destination క్లిక్ చేసి ఏ ప్రదేశం నుండైనా మార్గం పొందండి.",
                "hi": f"भारत और हैदराबाद ट्रांजिट नेटवर्क में {missing_str} नहीं मिला। सुझाव चुनें या किसी भी स्थान के लिए मैप पर Pin Origin / Pin Destination पर क्लिक करें।",
            },
        )

    origin_sum = to_stop_summary(origin_doc)
    dest_sum = to_stop_summary(dest_doc)

    if origin_sum.stop_id == dest_sum.stop_id:
        return PlanResult(
            status="same_stop",
            city_id=graph.city_id,
            data_disclaimer=graph.data_disclaimer,
            origin=origin_sum,
            destination=dest_sum,
            message={
                "en": f"Start and destination are both {origin_sum.name}. No transit ride is needed.",
                "te": f"ప్రారంభం మరియు గమ్యస్థానం రెండూ {origin_sum.name_te or origin_sum.name} మాత్రమే. ప్రయాణం అవసరం లేదు.",
                "hi": f"शुरुआत और गंतव्य दोनों {origin_sum.name_hi or origin_sum.name} ही हैं। यात्रा की आवश्यकता नहीं है।",
            },
            source_record_ids={"stops": [origin_sum.stop_id]},
        )

    # Effective allowed modes after applying disruptions (closed_modes)
    # Note: keep "walk" available for station interchanges unless explicitly removed AND not needed,
    # while checking preferred modes strictly.
    closed_modes = set(resolved_prefs.closed_modes)
    closed_routes = set(resolved_prefs.closed_route_ids)
    user_modes = set(resolved_prefs.allowed_modes) - closed_modes

    candidates = _discover_candidate_options(
        graph,
        origin_sum.stop_id,
        dest_sum.stop_id,
        user_modes,
        closed_routes,
        resolved_prefs,
    )

    matching = [opt for opt in candidates if opt.matches_preferences]
    preferred_unavailable = False
    unavailable_reason: dict[str, str] | None = None
    status: str = "ok"

    # Check if a live disruption blocked the baseline fastest route
    if matching and (closed_routes or closed_modes):
        baseline_all = _discover_candidate_options(
            graph,
            origin_sum.stop_id,
            dest_sum.stop_id,
            set(resolved_prefs.allowed_modes) | {"walk"},
            set(),
            PlannerPreferences(allowed_modes=resolved_prefs.allowed_modes),
        )
        if baseline_all:
            base_fastest = min(baseline_all, key=lambda o: o.total_time_mins)
            if any(r in closed_routes for r in base_fastest.route_ids_used) or any(
                m in closed_modes for m in base_fastest.modes_used
            ):
                preferred_unavailable = True
                closed_names = [
                    graph.routes_by_id[r]["line_code"]
                    for r in closed_routes
                    if r in graph.routes_by_id
                ] + [m.upper() for m in closed_modes]
                closed_label = ", ".join(closed_names) or "selected service"
                unavailable_reason = {
                    "en": f"Preferred route disrupted ({closed_label} closed). Showing live alternative routes below.",
                    "te": f"ప్రధాన మార్గం అంతరాయం ({closed_label} మూసివేయబడింది). ప్రత్యామ్నాయ మార్గాలు క్రింద ఉన్నాయి.",
                    "hi": f"पसंदीदा मार्ग बाधित है ({closed_label} बंद)। नीचे लाइव वैकल्पिक मार्ग दिखाए गए हैं।",
                }

    if matching:
        final_options = matching
    else:
        # Relax user filters (budget, max_transfers, allowed_modes) while STILL honoring physical disruptions
        relaxed_modes = ({"metro", "bus", "mmts", "train", "walk"} - closed_modes)
        relaxed_candidates = _discover_candidate_options(
            graph,
            origin_sum.stop_id,
            dest_sum.stop_id,
            relaxed_modes,
            closed_routes,
            resolved_prefs,
        )
        if not relaxed_candidates:
            return PlanResult(
                status="no_route",
                city_id=graph.city_id,
                data_disclaimer=graph.data_disclaimer,
                origin=origin_sum,
                destination=dest_sum,
                preferred_unavailable=True,
                unavailable_reason={
                    "en": "No connected transit path is available between these stops under the current active lines.",
                    "te": "ప్రస్తుత యాక్టివ్ లైన్ల ప్రకారం ఈ స్టాప్‌ల మధ్య కనెక్ట్ అయిన మార్గం అందుబాటులో లేదు.",
                    "hi": "वर्तमान सक्रिय लाइनों के तहत इन स्टॉप के बीच कोई जुड़ा हुआ मार्ग उपलब्ध नहीं है।",
                },
                message={
                    "en": "No route found in available transit data.",
                    "te": "అందుబాటులో ఉన్న డేటాలో మార్గం కనబడలేదు.",
                    "hi": "उपलब्ध ट्रांजिट डेटा में कोई मार्ग नहीं मिला।",
                },
            )

        status = "fallback_ok"
        preferred_unavailable = True

        def _human_reason(code: str, target_lang: str) -> str:
            if code.startswith("uses_excluded_mode:"):
                mode_name = code.split(":", 1)[1].upper()
                if target_lang == "te":
                    return f"తొలగించిన మోడ్ ({mode_name}) అవసరం"
                if target_lang == "hi":
                    return f"हटाया गया मोड ({mode_name}) आवश्यक है"
                return f"requires excluded mode ({mode_name})"
            if code.startswith("exceeds_budget:"):
                detail = code.split(":", 1)[1]
                if target_lang == "te":
                    return f"బడ్జెట్ మించిపోయింది ({detail})"
                if target_lang == "hi":
                    return f"बजट से अधिक ({detail})"
                return f"exceeds budget ({detail})"
            if code.startswith("exceeds_max_transfers:"):
                detail = code.split(":", 1)[1]
                if target_lang == "te":
                    return f"గరిష్ట మార్పులు మించాయి ({detail})"
                if target_lang == "hi":
                    return f"अधिकतम बदलाव से अधिक ({detail})"
                return f"exceeds max transfers ({detail})"
            if code.startswith("high_walking:"):
                detail = code.split(":", 1)[1]
                if target_lang == "te":
                    return f"ఎక్కువ నడక ({detail})"
                if target_lang == "hi":
                    return f"अधिक पैदल चलना ({detail})"
                return f"longer walk ({detail})"
            return code

        seen_codes: list[str] = []
        for opt in relaxed_candidates[:3]:
            for v in opt.violated_constraints:
                if v not in seen_codes:
                    seen_codes.append(v)

        en_r = "; ".join(_human_reason(c, "en") for c in seen_codes[:3]) or "strict filter constraints"
        te_r = "; ".join(_human_reason(c, "te") for c in seen_codes[:3]) or "కఠినమైన ఫిల్టర్లు"
        hi_r = "; ".join(_human_reason(c, "hi") for c in seen_codes[:3]) or "कड़े फ़िल्टर"
        unavailable_reason = {
            "en": f"No route matched all selected preferences ({en_r}). Showing best available alternatives instead.",
            "te": f"మీరు ఎంచుకున్న షరతులకు సరిపోయే మార్గం లేదు ({te_r}). అందుబాటులో ఉన్న ప్రత్యామ్నాయ మార్గాలు ఇక్కడ ఉన్నాయి.",
            "hi": f"आपकी सभी प्राथमिकताओं के अनुसार मार्ग उपलब्ध नहीं है ({hi_r})। इसके बजाय सर्वोत्तम उपलब्ध विकल्प दिखाए गए हैं।",
        }
        final_options = relaxed_candidates

    # Sort and cap to top 4 diverse options (keeping all pick winners)
    final_options.sort(key=lambda o: (o.total_time_mins, o.total_fare_inr, o.transfers))
    picks = select_curated_picks(final_options)
    picked_ids = {p.option_id for p in picks.values()}

    kept: list[RouteOption] = []
    for opt in final_options:
        if opt.option_id in picked_ids or len(kept) < 4:
            kept.append(opt)
    # Re-index cleanly while updating pick option_ids
    old_to_new: dict[str, str] = {}
    for idx, opt in enumerate(kept, start=1):
        new_id = f"OPT_{idx}"
        old_to_new[opt.option_id] = new_id
        opt.option_id = new_id
    for pick in picks.values():
        pick.option_id = old_to_new.get(pick.option_id, pick.option_id)

    all_stops = sorted({sid for o in kept for sid in o.stop_ids_used})
    all_routes = sorted({rid for o in kept for rid in o.route_ids_used if rid in graph.routes_by_id})
    all_records = sorted({rec for o in kept for rec in o.source_record_ids})

    return PlanResult(
        status=status,  # type: ignore[arg-type]
        city_id=graph.city_id,
        data_disclaimer=graph.data_disclaimer,
        origin=origin_sum,
        destination=dest_sum,
        options=kept,
        picks=picks,
        preferred_unavailable=preferred_unavailable,
        unavailable_reason=unavailable_reason,
        message={
            "en": f"Found {len(kept)} transit route option{'s' if len(kept) != 1 else ''} from {origin_sum.name} to {dest_sum.name}.",
            "te": f"{origin_sum.name_te or origin_sum.name} నుండి {dest_sum.name_te or dest_sum.name} కు {len(kept)} ప్రయాణ మార్గాలు లభించాయి.",
            "hi": f"{origin_sum.name_hi or origin_sum.name} से {dest_sum.name_hi or dest_sum.name} के लिए {len(kept)} मार्ग विकल्प मिले।",
        },
        source_record_ids={
            "stops": all_stops,
            "routes": all_routes,
            "all_records": all_records,
        },
    )
