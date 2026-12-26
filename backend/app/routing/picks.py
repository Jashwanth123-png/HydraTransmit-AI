"""Curated route picks (Fastest, Cheapest, Fewest Transfers, Balanced) with EN/TE/HI reasons."""

from __future__ import annotations

from app.routing.models import PickSummary, RouteOption


def _norm(val: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return (val - low) / (high - low)


def select_curated_picks(options: list[RouteOption]) -> dict[str, PickSummary]:
    """Tag options with Fastest, Cheapest, Fewest Transfers, and Balanced picks with explanations."""
    if not options:
        return {}

    for opt in options:
        opt.picks = []

    fastest = min(options, key=lambda o: (o.total_time_mins, o.transfers, o.total_fare_inr))
    cheapest = min(options, key=lambda o: (o.total_fare_inr, o.total_time_mins, o.transfers))
    fewest = min(options, key=lambda o: (o.transfers, o.total_time_mins, o.total_fare_inr))

    min_t, max_t = min(o.total_time_mins for o in options), max(o.total_time_mins for o in options)
    min_f, max_f = min(o.total_fare_inr for o in options), max(o.total_fare_inr for o in options)
    min_tr, max_tr = min(o.transfers for o in options), max(o.transfers for o in options)

    balanced = min(
        options,
        key=lambda o: (
            0.45 * _norm(o.total_time_mins, min_t, max_t)
            + 0.35 * _norm(o.total_fare_inr, min_f, max_f)
            + 0.20 * _norm(o.transfers, min_tr, max_tr),
            o.total_time_mins,
            o.total_fare_inr,
        ),
    )

    picks: dict[str, PickSummary] = {}

    fastest.picks.append("fastest")
    time_saved = max_t - fastest.total_time_mins
    fast_modes = " + ".join(m.upper() for m in fastest.modes_used if m != "walk") or "WALK"
    picks["fastest"] = PickSummary(
        pick_type="fastest",
        option_id=fastest.option_id,
        label_en="Fastest",
        label_te="వేగవంతమైనది",
        label_hi="सबसे तेज़",
        why_en=(
            f"Quickest arrival in {fastest.total_time_mins} mins via {fast_modes}"
            + (f" (saves {time_saved} mins vs slower options)." if time_saved > 0 else ".")
        ),
        why_te=(
            f"{fast_modes} ద్వారా {fastest.total_time_mins} నిమిషాల్లో వేగంగా చేరుకుంటుంది"
            + (f" ({time_saved} నిమిషాలు ఆదా అవుతుంది)." if time_saved > 0 else ".")
        ),
        why_hi=(
            f"{fast_modes} से {fastest.total_time_mins} मिनट में सबसे जल्दी पहुंचता है"
            + (f" ({time_saved} मिनट की बचत)।" if time_saved > 0 else "।")
        ),
    )

    cheapest.picks.append("cheapest")
    fare_saved = int(round(max_f - cheapest.total_fare_inr))
    cheap_modes = " + ".join(m.upper() for m in cheapest.modes_used if m != "walk") or "WALK"
    picks["cheapest"] = PickSummary(
        pick_type="cheapest",
        option_id=cheapest.option_id,
        label_en="Cheapest",
        label_te="చౌకైనది",
        label_hi="सबसे सस्ता",
        why_en=(
            f"Lowest fare at ₹{int(cheapest.total_fare_inr)} using {cheap_modes}"
            + (f" (saves ₹{fare_saved} vs costlier options)." if fare_saved > 0 else ".")
        ),
        why_te=(
            f"{cheap_modes} ద్వారా కేవలం ₹{int(cheapest.total_fare_inr)} తక్కువ ఛార్జీ"
            + (f" (₹{fare_saved} ఆదా)." if fare_saved > 0 else ".")
        ),
        why_hi=(
            f"{cheap_modes} से सिर्फ ₹{int(cheapest.total_fare_inr)} का सबसे कम किराया"
            + (f" (₹{fare_saved} की बचत)।" if fare_saved > 0 else "।")
        ),
    )

    fewest.picks.append("fewest_transfers")
    picks["fewest_transfers"] = PickSummary(
        pick_type="fewest_transfers",
        option_id=fewest.option_id,
        label_en="Fewest Transfers",
        label_te="తక్కువ మార్పులు",
        label_hi="सबसे कम बदलाव",
        why_en=(
            "Direct single-ride journey with 0 transfers."
            if fewest.transfers == 0
            else f"Only {fewest.transfers} interchange{'s' if fewest.transfers > 1 else ''}, minimizing waiting and switching."
        ),
        why_te=(
            "మధ్యలో వాహనం మారనవసరం లేని నేరుగా ప్రయాణం (0 మార్పులు)."
            if fewest.transfers == 0
            else f"కేవలం {fewest.transfers} మార్పుతో సులభమైన ప్రయాణం."
        ),
        why_hi=(
            "बिना किसी बदलाव के सीधी यात्रा (0 ट्रांसफर)।"
            if fewest.transfers == 0
            else f"केवल {fewest.transfers} इंटरचेंज के साथ आसान सफर।"
        ),
    )

    balanced.picks.append("balanced")
    picks["balanced"] = PickSummary(
        pick_type="balanced",
        option_id=balanced.option_id,
        label_en="Balanced",
        label_te="సమతుల్యమైనది",
        label_hi="संतुलित विकल्प",
        why_en=(
            f"Best overall trade-off: {balanced.total_time_mins} mins, ₹{int(balanced.total_fare_inr)}, "
            f"and {balanced.transfers} transfer{'s' if balanced.transfers != 1 else ''}."
        ),
        why_te=(
            f"సమయం ({balanced.total_time_mins} నిమి.), ధర (₹{int(balanced.total_fare_inr)}), "
            f"మార్పులు ({balanced.transfers}) మధ్య ఉత్తమ ఎంపిక."
        ),
        why_hi=(
            f"समय ({balanced.total_time_mins} मिनट), किराया (₹{int(balanced.total_fare_inr)}) "
            f"और बदलाव ({balanced.transfers}) का सबसे अच्छा संतुलन।"
        ),
    )

    return picks
