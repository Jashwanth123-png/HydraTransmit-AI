"""Deterministic multilingual query parser and grounded response generator for Gemini fallbacks."""

from __future__ import annotations

import re
from typing import Any

from app.ai.tools import GroundedTransitTools
from app.routing.graph import TransitGraph


def detect_language(text: str, preferred_lang: str | None = None) -> str:
    """Detect Telugu or Hindi script or explicit language preference."""
    if re.search(r"[\u0c00-\u0c7f]", text):
        return "te"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    lower = text.lower()
    if any(tok in lower for tok in ("in telugu", "telugu lo", "telugu")):
        return "te"
    if any(tok in lower for tok in ("in hindi", "hindi me", "hindi")):
        return "hi"
    if preferred_lang in {"en", "te", "hi"}:
        return preferred_lang
    return "en"


def _extract_stops_from_text(text: str, graph: TransitGraph) -> list[str]:
    """Find mentioned stops ordered by their first character offset in the query."""
    lower = text.lower()
    hint_mmts = any(k in lower for k in ("mmts", "ఎంఎంటీఎస్", "एमएमटीएस"))
    hint_metro = any(k in lower for k in ("metro", "మెట్రో", "मेट्रो"))
    matches: list[tuple[int, int, int, str]] = []  # (start_pos, -length, -mode_boost, stop_id)

    for sid, doc in graph.stops_by_id.items():
        modes = set(doc.get("modes", []))
        mode_boost = 0
        if hint_mmts and "mmts" in modes:
            mode_boost += 2
        if hint_metro and "metro" in modes:
            mode_boost += 1
        terms = [doc["name"], doc.get("name_te", ""), doc.get("name_hi", ""), *doc.get("aliases", [])]
        for term in terms:
            t = term.strip()
            if len(t) < 3:
                continue
            pos = lower.find(t.lower()) if t.isascii() else text.find(t)
            if pos != -1:
                matches.append((pos, -len(t), -mode_boost, sid))

    # Keep longest match at overlapping positions (preferring hinted mode on ties) and preserve order of mention
    matches.sort(key=lambda m: (m[0], m[1], m[2], m[3]))
    ordered_ids: list[str] = []
    occupied: list[tuple[int, int]] = []
    for pos, neg_len, _, sid in matches:
        end = pos + (-neg_len)
        if any(not (end <= s or pos >= e) for s, e in occupied):
            continue
        occupied.append((pos, end))
        if sid not in ordered_ids:
            ordered_ids.append(sid)
    return ordered_ids


def _parse_preferences(text: str, prev_prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    lower = text.lower()
    prefs: dict[str, Any] = dict(prev_prefs or {})

    # Mode preferences
    only_metro = any(k in lower for k in ("metro only", "only metro", "మెట్రో మాత్రమే", "केवल मेट्रो", "सिर्फ मेट्रो"))
    only_bus = any(k in lower for k in ("bus only", "only bus", "బస్సు మాత్రమే", "केवल बस", "सिर्फ बस"))
    only_mmts = any(k in lower for k in ("mmts only", "only mmts"))
    only_train = any(k in lower for k in ("train only", "only train", "రైలు మాత్రమే", "केवल ट्रेन", "सिर्फ ट्रेन"))
    if only_metro:
        prefs["allowed_modes"] = ["metro", "walk"]
    elif only_bus:
        prefs["allowed_modes"] = ["bus", "walk"]
    elif only_mmts:
        prefs["allowed_modes"] = ["mmts", "walk"]
    elif only_train:
        prefs["allowed_modes"] = ["train", "walk"]

    # Budget extraction (e.g., "under 30", "budget 40", "₹25", "30 రూపాయల")
    m_budget = re.search(r"(?:under|below|within|budget|max|less than|₹|rs\.?)\s*(\d{1,4})", lower)
    if not m_budget:
        m_budget = re.search(r"(\d{1,4})\s*(?:రూపాయ|रुपये|rupees)", text)
    if m_budget:
        prefs["max_budget"] = float(m_budget.group(1))

    # Transfers
    if any(k in lower for k in ("direct", "no transfer", "0 transfer", "zero transfer", "నేరుగా", "सीधी", "बिना बदलाव")):
        prefs["max_transfers"] = 0

    # Less walking
    if any(k in lower for k in ("less walk", "minimal walk", "తక్కువ నడక", "कम पैदल")):
        prefs["less_walking"] = True

    # Smart card
    if any(k in lower for k in ("smart card", "స్మార్ట్ కార్డ్", "स्मार्ट कार्ड")):
        prefs["use_smart_card"] = True

    # Disruptions ("without blue line", "red line closed")
    closed: list[str] = list(prefs.get("closed_route_ids", []))
    if any(k in lower for k in ("without blue", "blue line closed", "blue closed", "బ్లూ లైన్ మూసి")):
        if "R_METRO_BLUE" not in closed:
            closed.append("R_METRO_BLUE")
    if any(k in lower for k in ("without red", "red line closed", "red closed", "రెడ్ లైన్ మూసి")):
        if "R_METRO_RED" not in closed:
            closed.append("R_METRO_RED")
    if any(k in lower for k in ("without green", "green line closed", "green closed")):
        if "R_METRO_GREEN" not in closed:
            closed.append("R_METRO_GREEN")
    if closed:
        prefs["closed_route_ids"] = closed

    return prefs


def format_grounded_route_reply(plan_dict: dict[str, Any], lang: str, focus_pick: str | None = None) -> str:
    """Format verified tool output into EN/TE/HI text without inventing any figures."""
    status = plan_dict["status"]
    if status in {"same_stop", "unknown_stop", "no_route"}:
        msg = plan_dict["message"].get(lang) or plan_dict["message"]["en"]
        sug = plan_dict.get("suggestions") or {}
        if sug:
            flat = [name for items in sug.values() for name in items][:4]
            if flat:
                msg += f" ({', '.join(flat)})"
        return msg

    options = plan_dict.get("options", [])
    picks = plan_dict.get("picks", {})
    if not options:
        return plan_dict["message"].get(lang) or plan_dict["message"]["en"]

    target_opt = options[0]
    if focus_pick and focus_pick in picks:
        pid = picks[focus_pick]["option_id"]
        target_opt = next((o for o in options if o["option_id"] == pid), options[0])
    elif "balanced" in picks:
        pid = picks["balanced"]["option_id"]
        target_opt = next((o for o in options if o["option_id"] == pid), options[0])

    orig = plan_dict["origin"]
    dest = plan_dict["destination"]
    orig_name = orig.get(f"name_{lang}") or orig["name"] if lang != "en" else orig["name"]
    dest_name = dest.get(f"name_{lang}") or dest["name"] if lang != "en" else dest["name"]

    lines: list[str] = []
    if plan_dict.get("preferred_unavailable") and plan_dict.get("unavailable_reason"):
        lines.append(plan_dict["unavailable_reason"].get(lang) or plan_dict["unavailable_reason"]["en"])

    legs_summary = " -> ".join(
        f"{lg['route_name']} ({lg['from']} to {lg['to']}, ₹{int(lg['fare_inr'])})"
        for lg in target_opt["legs"]
    )
    if lang == "te":
        lines.append(
            f"{orig_name} నుండి {dest_name} కు ఉత్తమ ఎంపిక: {target_opt['total_time_mins']} నిమిషాలు, "
            f"₹{int(target_opt['total_fare_inr'])}, {target_opt['transfers']} మార్పులు."
        )
        lines.append(f"వివరాలు: {legs_summary}.")
    elif lang == "hi":
        lines.append(
            f"{orig_name} से {dest_name} के लिए अनुशंसित मार्ग: {target_opt['total_time_mins']} मिनट, "
            f"₹{int(target_opt['total_fare_inr'])}, {target_opt['transfers']} बदलाव।"
        )
        lines.append(f"चरण: {legs_summary}।")
    else:
        lines.append(
            f"From {orig_name} to {dest_name}: recommended option takes {target_opt['total_time_mins']} mins, "
            f"costs ₹{int(target_opt['total_fare_inr'])}, with {target_opt['transfers']} transfer(s)."
        )
        lines.append(f"Steps: {legs_summary}.")
        if len(options) > 1 and "cheapest" in picks and "fastest" in picks:
            c_id = picks["cheapest"]["option_id"]
            f_id = picks["fastest"]["option_id"]
            c_opt = next((o for o in options if o["option_id"] == c_id), None)
            f_opt = next((o for o in options if o["option_id"] == f_id), None)
            if c_opt and f_opt and c_id != f_id:
                lines.append(
                    f"Alternatives: Fastest is {f_opt['total_time_mins']} mins (₹{int(f_opt['total_fare_inr'])}); "
                    f"Cheapest is ₹{int(c_opt['total_fare_inr'])} ({c_opt['total_time_mins']} mins)."
                )

    return "\n".join(lines)


async def run_deterministic_fallback(
    tools: GroundedTransitTools,
    message: str,
    lang: str,
    session_context: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Deterministic fallback intent router calling the exact same MongoDB tools."""
    graph = await tools._get_graph()
    lower = message.lower()
    updated_ctx = dict(session_context)

    # 0. Friendly voice/chat greeting
    if re.fullmatch(
        r"\s*(?:hi|hello|hey|namaste|namaskaram|good\s+(?:morning|afternoon|evening)|నమస్కారం|హలో|नमस्ते|हेलो)[!.\s]*",
        lower,
    ):
        greetings = {
            "en": (
                "Hello! I'm HydraTransit AI. Ask me by voice or text about any route across India or Hyderabad, "
                "for example: 'Miyapur to Secunderabad', 'Warangal to Kondapur', 'cheapest option', or 'how to buy a Metro ticket'."
            ),
            "te": (
                "నమస్కారం! నేను హైడ్రాట్రాన్సిట్ AI. వాయిస్ లేదా టెక్స్ట్ ద్వారా ఏదైనా మార్గం అడగండి, "
                "ఉదాహరణకు: 'మియాపూర్ నుండి సికింద్రాబాద్ ఎలా వెళ్ళాలి?' లేదా 'మెట్రో టికెట్ ఎలా తీసుకోవాలి?'."
            ),
            "hi": (
                "नमस्ते! मैं हाइड्राट्रांजिट AI हूँ। आवाज़ या टेक्स्ट से भारत या हैदराबाद के किसी भी मार्ग के बारे में पूछें, "
                "जैसे: 'मियापुर से सिकंदराबाद कैसे जाएं?' या 'मेट्रो टिकट कैसे खरीदें?'।"
            ),
        }
        return greetings.get(lang, greetings["en"]), updated_ctx

    # 1. Ticketing question
    if any(k in lower for k in ("ticket", "qr", "uts", "t24", "pass", "book", "irctc", "టికెట్", "పాస్", "टिकट", "पास", "बुकिंग")):
        mode = None
        if "metro" in lower or "మెట్రో" in message or "मेट्रो" in message:
            mode = "metro"
        elif "mmts" in lower:
            mode = "mmts"
        elif "train" in lower or "irctc" in lower or "vande" in lower or "రైలు" in message or "ट्रेन" in message:
            mode = "train"
        elif "bus" in lower or "బస్సు" in message or "बस" in message:
            mode = "bus"
        res = await tools.get_ticketing(mode=mode)
        docs = res.get("ticketing", [])
        if not docs:
            return "No ticketing procedure found in database.", updated_ctx
        lines = []
        for d in docs:
            title = d.get(f"title_{lang}") or d["title"] if lang != "en" else d["title"]
            summary = d.get(f"summary_{lang}") or d["summary"] if lang != "en" else d["summary"]
            steps = d.get(f"steps_{lang}") or d["steps"] if lang != "en" else d["steps"]
            lines.append(f"**{title}**: {summary} " + " ".join(f"({i+1}) {s}" for i, s in enumerate(steps[:3])))
        return "\n\n".join(lines), updated_ctx

    # 2. Extract stop mentions
    stop_ids = _extract_stops_from_text(message, graph)

    # Check explicit "from X to Y" or "X to Y" pattern with potentially unknown/typo stop names!
    m_from_to = re.search(
        r"(?:from\s+)?([a-z0-9\s\-\.]+?)\s+to\s+([a-z0-9\s\-\.?]+)",
        lower,
    )
    if len(stop_ids) >= 2:
        from_q, to_q = stop_ids[0], stop_ids[1]
        prefs = _parse_preferences(message)
        updated_ctx["last_origin"] = from_q
        updated_ctx["last_destination"] = to_q
        updated_ctx["last_preferences"] = prefs
        plan_res = await tools.find_routes(from_q, to_q, **prefs)
        focus = "cheapest" if any(k in lower for k in ("cheap", "low cost", "చౌక", "सस्ता")) else (
            "fastest" if any(k in lower for k in ("fast", "quick", "వేగ", "तेज", "जल्दी")) else None
        )
        updated_ctx["focus_pick"] = focus
        return format_grounded_route_reply(plan_res, lang, focus), updated_ctx

    if m_from_to and len(stop_ids) < 2:
        raw_from = m_from_to.group(1).strip()
        raw_to = m_from_to.group(2).strip(" ?.")
        plan_res = await tools.find_routes(raw_from, raw_to)
        return format_grounded_route_reply(plan_res, lang), updated_ctx

    # 3. Single stop mentioned -> could be stop info OR "same stop" OR follow-up destination change
    if len(stop_ids) == 1:
        if any(k in lower for k in ("about", "landmark", "routes at", "which line", "info", "ఎక్కడ", "వివరాలు", "कहाँ", "जानकारी")):
            info = await tools.get_stop_info(stop_ids[0])
            if info.get("found"):
                st = info["stop"]
                r_names = ", ".join(r["name"] for r in info["routes"][:5])
                return f"{st['name']} ({st.get('landmark', '')}) is served by: {r_names}.", updated_ctx
        if updated_ctx.get("last_origin") and any(k in lower for k in ("instead", "to ", "from ", "బదులుగా", "की जगह")):
            from_q = updated_ctx["last_origin"]
            to_q = stop_ids[0]
            updated_ctx["last_destination"] = to_q
            plan_res = await tools.find_routes(from_q, to_q, **updated_ctx.get("last_preferences", {}))
            return format_grounded_route_reply(plan_res, lang), updated_ctx
        # If query explicitly repeats stop ("Miyapur to Miyapur")
        stop_name = graph.stops_by_id[stop_ids[0]]["name"]
        if re.search(rf"\b{re.escape(stop_name.lower())}\b.*\b{re.escape(stop_name.lower())}\b", lower):
            plan_res = await tools.find_routes(stop_ids[0], stop_ids[0])
            return format_grounded_route_reply(plan_res, lang), updated_ctx
        info = await tools.get_stop_info(stop_ids[0])
        if info.get("found"):
            st = info["stop"]
            r_names = ", ".join(r["name"] for r in info["routes"][:5])
            return f"{st['name']} ({st.get('landmark', '')}) — modes: {', '.join(st['modes'])}. Routes: {r_names}.", updated_ctx

    # 4. Follow-up on existing route context (cheaper / faster / only metro / budget / no transfers / blue line closed)
    follow_up_keywords = (
        "cheap", "fast", "quick", "metro", "bus", "mmts", "direct", "transfer",
        "budget", "under", "walk", "without", "closed", "smart card",
        "చౌక", "వేగ", "మెట్రో", "బస్సు", "సస్తా", "सस्ता", "तेज", "मेट्रो", "बस", "किराया",
    )
    if updated_ctx.get("last_origin") and updated_ctx.get("last_destination") and any(
        k in lower for k in follow_up_keywords
    ):
        prefs = _parse_preferences(message, updated_ctx.get("last_preferences"))
        updated_ctx["last_preferences"] = prefs
        plan_res = await tools.find_routes(
            updated_ctx["last_origin"],
            updated_ctx["last_destination"],
            **prefs,
        )
        focus = "cheapest" if any(k in lower for k in ("cheap", "చౌక", "सस्ता")) else (
            "fastest" if any(k in lower for k in ("fast", "quick", "వేగ", "तेज")) else None
        )
        updated_ctx["focus_pick"] = focus
        return format_grounded_route_reply(plan_res, lang, focus), updated_ctx

    # 5. Standalone fare question
    if any(k in lower for k in ("fare", "cost", "price", "ticket price", "ఛార్జీ", "ధర", "किराया")):
        mode = (
            "metro"
            if ("metro" in lower or "మెట్రో" in message or "मेट्रो" in message)
            else "mmts"
            if "mmts" in lower
            else "train"
            if ("train" in lower or "express" in lower or "rail" in lower or "రైలు" in message or "ट्रेन" in message)
            else "bus"
        )
        m_stops = re.search(r"(\d+)\s*(?:stop|station|స్టాప్|स्टॉप)", lower)
        cnt = int(m_stops.group(1)) if m_stops else 4
        fare_res = await tools.get_fare(mode=mode, stops_count=cnt)
        return (
            f"{mode.upper()} fare for {cnt} stops is ₹{int(fare_res['final_fare_inr'])} "
            f"({fare_res.get('notes', '')}).",
            updated_ctx,
        )

    # 6. Unclear / out-of-scope query
    clarify = {
        "en": (
            "I couldn't identify both origin and destination stops in your message. "
            "Try asking about any India or Hyderabad stop, e.g. 'How do I go from Miyapur to Secunderabad?', "
            "'Warangal to Kondapur', 'Bengaluru to Delhi', or 'How do Metro tickets work?'"
        ),
        "te": (
            "మీ సందేశంలో ప్రారంభ మరియు గమ్య స్టాప్‌లు స్పష్టంగా కనిపించలేదు. "
            "ఏదైనా భారత్ లేదా హైదరాబాద్ స్టాప్ గురించి అడగండి, ఉదా: 'మియాపూర్ నుండి సికింద్రాబాద్ ఎలా వెళ్ళాలి?', 'వరంగల్ నుండి కొండాపూర్', లేదా 'మెట్రో టికెట్ ఎలా తీసుకోవాలి?'"
        ),
        "hi": (
            "आपके संदेश में प्रारंभ और गंतव्य स्टॉप स्पष्ट नहीं मिले। "
            "भारत या हैदराबाद के किसी भी स्टॉप के बारे में पूछें, उदा: 'मियापुर से सिकंदराबाद कैसे जाएं?', 'बेंगलुरु से दिल्ली', या 'मेट्रो टिकट कैसे खरीदें?'"
        ),
    }
    return clarify.get(lang, clarify["en"]), updated_ctx
