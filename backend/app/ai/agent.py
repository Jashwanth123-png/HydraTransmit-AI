"""Gemini API tool-calling agent with strict anti-hallucination grounding and deterministic fallback."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from google import genai
from google.genai import types

from app.ai.fallback_parser import detect_language, run_deterministic_fallback
from app.ai.tools import GroundedTransitTools, TrustRecorder
from app.config import get_settings
from app.monitoring import record_chat_turn, record_llm_error, record_llm_usage

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = """You are HydraTransit AI, a Multi-Modal Journey Assistant (Metro, Bus, Train, MMTS Rail, Walking).

STRICT GROUNDING RULES (NEVER VIOLATE):
1. You MUST obtain all routes, stops, travel times, wait times, transfers, fares, and ticketing rules exclusively by calling your provided tools (`find_routes`, `get_fare`, `get_stop_info`, `get_ticketing`).
2. NEVER invent, estimate, or guess any stop name, route number, travel duration, fare in INR, or ticketing policy.
3. If a tool returns `unknown_stop`, `same_stop`, `no_route`, or missing information, clearly state that the data is unavailable and offer only suggestions returned by the tool.
4. Keep explanations concise, helpful, and beginner-friendly: highlight Boarding Stop, Interchange Stop(s), Destination Stop, total time, total fare in ₹, and why a pick (Fastest/Cheapest/Fewest Transfers/Balanced) fits.
5. Respond in the requested language code:
   - `en`: clear English
   - `te`: natural Telugu (తెలుగు)
   - `hi`: natural Hindi (हिंदी)
6. Use clean bullet points and **bold** labels; avoid excessive markdown headings (###) and never label responses as sample data.
"""


def _build_tool_declarations() -> list[types.FunctionDeclaration]:
    return [
        types.FunctionDeclaration(
            name="find_routes",
            description="Find deterministic multi-modal transit routes between any two India or Hyderabad stops (or lat, lng coordinates) from MongoDB.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "from_stop": types.Schema(type=types.Type.STRING, description="Origin stop name or ID"),
                    "to_stop": types.Schema(type=types.Type.STRING, description="Destination stop name or ID"),
                    "allowed_modes": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Subset of metro, bus, mmts, train, walk",
                    ),
                    "max_budget": types.Schema(type=types.Type.NUMBER, description="Optional max fare in INR"),
                    "max_transfers": types.Schema(type=types.Type.INTEGER, description="Optional max transfers (0..5)"),
                    "less_walking": types.Schema(type=types.Type.BOOLEAN, description="Prefer less walking"),
                    "closed_route_ids": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Route IDs currently disrupted or excluded",
                    ),
                    "use_smart_card": types.Schema(type=types.Type.BOOLEAN, description="Apply Metro Smart Card discount"),
                },
                required=["from_stop", "to_stop"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_fare",
            description="Look up exact INR fare slabs from MongoDB for a mode and stop count.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "mode": types.Schema(type=types.Type.STRING, description="metro, bus, mmts, train, or walk"),
                    "stops_count": types.Schema(type=types.Type.INTEGER, description="Number of stops traveled"),
                    "route_id": types.Schema(type=types.Type.STRING, description="Optional specific route_id e.g. R_BUS_PUSHPAK_AJ"),
                    "use_smart_card": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["mode"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_stop_info",
            description="Look up stop details, landmarks, serving routes, and nearby walking transfers.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Stop name, alias, or stop_id"),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_ticketing",
            description="Get Metro, Bus, Indian Railways, or MMTS ticketing procedures and tips from MongoDB.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "mode": types.Schema(type=types.Type.STRING, description="Optional mode filter: metro, bus, mmts, or train"),
                },
            ),
        ),
    ]


def _has_usable_gemini_key(api_key: str) -> bool:
    cleaned = api_key.strip()
    return bool(cleaned) and not cleaned.startswith("your_") and len(cleaned) >= 12


async def run_chat_turn(
    db: Any,
    message: str,
    preferred_lang: str = "en",
    history: list[dict[str, str]] | None = None,
    session_context: dict[str, Any] | None = None,
    force_fallback: bool = False,
) -> dict[str, Any]:
    """Execute one chat turn via Gemini function calling or deterministic fallback."""
    t_start = time.perf_counter()
    settings = get_settings()
    lang = detect_language(message, preferred_lang)
    recorder = TrustRecorder()
    tools = GroundedTransitTools(db, recorder)
    ctx = dict(session_context or {})

    use_gemini = (not force_fallback) and _has_usable_gemini_key(settings.gemini_api_key)
    if use_gemini:
        try:
            client = genai.Client(api_key=settings.gemini_api_key)
            tool_map = {
                "find_routes": tools.find_routes,
                "get_fare": tools.get_fare,
                "get_stop_info": tools.get_stop_info,
                "get_ticketing": tools.get_ticketing,
            }

            contents: list[types.Content] = []
            for turn in (history or [])[-8:]:
                role = "model" if turn.get("role") == "assistant" else "user"
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=turn.get("content", ""))]))

            ctx_hint = ""
            if ctx.get("last_origin") and ctx.get("last_destination"):
                ctx_hint = (
                    f"\n[Conversation Context: previous origin={ctx['last_origin']}, "
                    f"previous destination={ctx['last_destination']}, previous_prefs={ctx.get('last_preferences', {})}]"
                )
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=f"[Target reply language: {lang}]{ctx_hint}\n{message}")],
                )
            )

            config = types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                tools=[types.Tool(function_declarations=_build_tool_declarations())],
                temperature=0.1,
            )

            for _ in range(4):
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=settings.gemini_model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=15.0,
                )

                usage = getattr(response, "usage_metadata", None)
                if usage is not None:
                    p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                    c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                    t_tok = int(getattr(usage, "total_token_count", 0) or (p_tok + c_tok))
                    record_llm_usage(settings.gemini_model, p_tok, c_tok, t_tok, status="ok")
                else:
                    record_llm_usage(settings.gemini_model, 0, 0, 0, status="ok")

                fn_calls = response.function_calls
                if not fn_calls:
                    reply_text = (response.text or "").strip()
                    if reply_text:
                        if recorder.latest_plan and recorder.latest_plan.origin and recorder.latest_plan.destination:
                            ctx["last_origin"] = recorder.latest_plan.origin.stop_id
                            ctx["last_destination"] = recorder.latest_plan.destination.stop_id
                        has_grounded_records = any(bool(tr.get("record_ids")) for tr in recorder.traces)
                        record_chat_turn(lang, "gemini", time.perf_counter() - t_start, has_grounded_records)
                        return {
                            "reply": reply_text,
                            "language": lang,
                            "plan": recorder.latest_plan.model_dump() if recorder.latest_plan else None,
                            "trust_trace": recorder.traces,
                            "engine": "gemini",
                            "session_context": ctx,
                            "data_disclaimer": settings.data_disclaimer,
                        }
                    break

                if response.candidates and response.candidates[0].content:
                    contents.append(response.candidates[0].content)

                fn_parts: list[types.Part] = []
                for call in fn_calls:
                    fn = tool_map.get(call.name)
                    args = dict(call.args or {})
                    if fn is None:
                        result_obj = {"error": f"Unknown tool {call.name}"}
                    else:
                        result_obj = await fn(**args)
                    fn_parts.append(
                        types.Part.from_function_response(
                            name=call.name,
                            response={"result": result_obj},
                        )
                    )
                contents.append(types.Content(role="user", parts=fn_parts))

        except Exception as exc:
            record_llm_error(settings.gemini_model, type(exc).__name__)
            logger.warning("Gemini chat failed, switching to deterministic fallback: %s", exc)

    # Deterministic fallback (works without Gemini API key or when Gemini fails)
    fallback_recorder = TrustRecorder()
    fallback_tools = GroundedTransitTools(db, fallback_recorder)
    reply, updated_ctx = await run_deterministic_fallback(fallback_tools, message, lang, ctx)
    focus_pick = updated_ctx.pop("focus_pick", None)
    focus_option_id = None
    if fallback_recorder.latest_plan and focus_pick and focus_pick in fallback_recorder.latest_plan.picks:
        focus_option_id = fallback_recorder.latest_plan.picks[focus_pick].option_id
    has_grounded_records = any(bool(tr.get("record_ids")) for tr in fallback_recorder.traces)
    record_chat_turn(lang, "deterministic_fallback", time.perf_counter() - t_start, has_grounded_records)
    return {
        "reply": reply,
        "language": lang,
        "plan": fallback_recorder.latest_plan.model_dump() if fallback_recorder.latest_plan else None,
        "focus_option_id": focus_option_id,
        "trust_trace": fallback_recorder.traces,
        "engine": "deterministic_fallback",
        "session_context": updated_ctx,
        "data_disclaimer": settings.data_disclaimer,
    }
