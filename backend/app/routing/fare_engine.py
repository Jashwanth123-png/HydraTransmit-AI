"""Deterministic fare calculation engine reading solely from MongoDB fares records."""

from __future__ import annotations

from typing import Any

from app.routing.models import LegSegment


def _lookup_slab_fare(slabs: list[dict[str, Any]], units: int) -> float:
    """Resolve slab price for a given hop/unit count."""
    if units <= 0:
        for slab in slabs:
            if slab["min_units"] <= 0 <= slab["max_units"]:
                return float(slab["fare"])
        return 0.0

    for slab in slabs:
        if slab["min_units"] <= units <= slab["max_units"]:
            return float(slab["fare"])

    # Fallback to highest defined slab if hop count exceeds max_units
    highest = max(slabs, key=lambda s: s["max_units"])
    return float(highest["fare"])


def select_fare_rule(
    fares: list[dict[str, Any]],
    mode: str,
    route_id: str | None = None,
    city_id: str | None = None,
) -> dict[str, Any] | None:
    """Select route-specific fare rule, else city+mode default, else mode default."""
    if route_id:
        for fare in fares:
            if fare.get("mode") == mode and fare.get("route_id") == route_id:
                return fare
    if city_id:
        for fare in fares:
            if fare.get("mode") == mode and fare.get("city_id") == city_id and not fare.get("route_id"):
                return fare
    for fare in fares:
        if fare.get("mode") == mode and not fare.get("route_id"):
            return fare
    return None


def compute_legs_fare(
    legs: list[LegSegment],
    fares: list[dict[str, Any]],
    use_smart_card: bool = False,
) -> tuple[float, list[str]]:
    """
    Compute exact INR fare across legs and annotate each LegSegment.

    Metro paid-area interchanges (consecutive metro legs separated at most by a paid-area
    interchange walk) share a single station-slab ticket across combined Metro hops.
    MMTS suburban rail consecutive legs inside rail stations likewise combine hops.
    """
    total_fare = 0.0
    used_fare_ids: list[str] = []

    idx = 0
    n = len(legs)
    while idx < n:
        leg = legs[idx]
        if leg.mode == "walk":
            rule = select_fare_rule(fares, "walk")
            if rule and rule["fare_id"] not in used_fare_ids:
                used_fare_ids.append(rule["fare_id"])
            leg.fare_inr = 0.0
            if leg.is_paid_area_interchange:
                leg.fare_note = "Inside paid Metro concourse (no extra ticket)"
            else:
                leg.fare_note = "Walking link (Rs 0)"
            idx += 1
            continue

        if leg.mode in {"metro", "mmts"}:
            mode = leg.mode
            group_indices = [idx]
            total_hops = leg.stop_count
            j = idx + 1
            # Group contiguous legs of the same rail mode (or connected via paid-area/same-station transfer)
            while j < n:
                nxt = legs[j]
                if nxt.mode == mode:
                    group_indices.append(j)
                    total_hops += nxt.stop_count
                    j += 1
                elif nxt.mode == "walk" and nxt.is_paid_area_interchange and j + 1 < n and legs[j + 1].mode == mode:
                    nxt.fare_inr = 0.0
                    nxt.fare_note = "Inside paid Metro concourse (no extra ticket)"
                    j += 1
                else:
                    break

            rule = select_fare_rule(fares, mode, leg.route_id, leg.route_city_id)
            if rule is None:
                raise ValueError(f"Missing fare rule in database for mode={mode}")
            if rule["fare_id"] not in used_fare_ids:
                used_fare_ids.append(rule["fare_id"])

            fare_val = _lookup_slab_fare(rule["slabs"], total_hops)
            discount_pct = float(rule.get("smart_card_discount_pct", 0.0))
            if use_smart_card and discount_pct > 0:
                fare_val = round(fare_val * (1.0 - discount_pct / 100.0))

            first_idx = group_indices[0]
            legs[first_idx].fare_inr = float(fare_val)
            if len(group_indices) > 1:
                legs[first_idx].fare_note = f"Combined {mode.upper()} fare ({total_hops} stops)"
                for extra_i in group_indices[1:]:
                    legs[extra_i].fare_inr = 0.0
                    legs[extra_i].fare_note = f"Covered by continuous {mode.upper()} ticket"
            else:
                legs[first_idx].fare_note = f"{total_hops} stop{'s' if total_hops != 1 else ''}"
                if use_smart_card and discount_pct > 0:
                    legs[first_idx].fare_note += f" (Smart Card -{int(discount_pct)}%)"

            total_fare += float(fare_val)
            idx = j
            continue

        # Bus, intercity Train, or other per-boarding mode
        rule = select_fare_rule(fares, leg.mode, leg.route_id, leg.route_city_id)
        if rule is None:
            raise ValueError(f"Missing fare rule in database for mode={leg.mode}, route={leg.route_id}")
        if rule["fare_id"] not in used_fare_ids:
            used_fare_ids.append(rule["fare_id"])

        fare_val = _lookup_slab_fare(rule["slabs"], leg.stop_count)
        leg.fare_inr = float(fare_val)
        leg.fare_note = "Flat express fare" if rule["pricing_model"] == "flat_route" else f"{leg.stop_count} stops"
        total_fare += float(fare_val)
        idx += 1

    return round(total_fare, 2), used_fare_ids
