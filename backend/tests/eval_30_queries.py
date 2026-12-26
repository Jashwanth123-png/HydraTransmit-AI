"""30-query multilingual evaluation suite (10 English, 10 Telugu, 10 Hindi) reporting real accuracy."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from app.ai.agent import run_chat_turn
from app.config import BACKEND_DIR
from app.db.seed import seed_database
from tests.in_memory_db import InMemoryAsyncDatabase


@dataclass
class EvalCase:
    qid: str
    lang: str
    query: str
    expected_tool: str | None
    expected_status: str | None = None
    expected_origin: str | None = None
    expected_dest: str | None = None
    context_seed: dict[str, Any] | None = None
    must_contain_any: tuple[str, ...] = ()


EVAL_30_CASES: list[EvalCase] = [
    # --- 10 English Queries ---
    EvalCase("EN_01", "en", "How do I go from Miyapur to Secunderabad?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY"),
    EvalCase("EN_02", "en", "Cheapest route from HITEC City to Charminar", "find_routes", "ok", "HYD_HITEC_CITY", "HYD_CHARMINAR"),
    EvalCase("EN_03", "en", "Fastest way from Gachibowli to RGIA Airport", "find_routes", "ok", "HYD_GACHIBOWLI", "HYD_RGIA_AIRPORT"),
    EvalCase("EN_04", "en", "What is the cheapest option?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY", context_seed={"last_origin": "HYD_MIYAPUR", "last_destination": "HYD_SEC_RLY"}),
    EvalCase("EN_05", "en", "Only metro from Raidurg to LB Nagar", "find_routes", "ok", "HYD_RAIDURG", "HYD_LB_NAGAR"),
    EvalCase("EN_06", "en", "How do I buy a Metro ticket?", "get_ticketing", None, must_contain_any=("QR", "Smart Card", "AFC")),
    EvalCase("EN_07", "en", "Tell me about Ameerpet stop", "get_stop_info", None, must_contain_any=("Ameerpet", "Metro")),
    EvalCase("EN_08", "en", "What is the metro fare for 5 stops?", "get_fare", None, must_contain_any=("25", "₹25")),
    EvalCase("EN_09", "en", "From Atlantis to Ameerpet", "find_routes", "unknown_stop"),
    EvalCase("EN_10", "en", "hello good morning", None, None, must_contain_any=("hydratransit ai", "ask me", "couldn't identify", "try asking")),

    # --- 10 Telugu Queries ---
    EvalCase("TE_01", "te", "మియాపూర్ నుండి సికింద్రాబాద్ ఎలా వెళ్ళాలి?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY"),
    EvalCase("TE_02", "te", "హైటెక్ సిటీ నుండి చార్మినార్ కు దారి చెప్పండి", "find_routes", "ok", "HYD_HITEC_CITY", "HYD_CHARMINAR"),
    EvalCase("TE_03", "te", "గచ్చిబౌలి నుండి శంషాబాద్ విమానాశ్రయం ఎలా వెళ్ళాలి?", "find_routes", "ok", "HYD_GACHIBOWLI", "HYD_RGIA_AIRPORT"),
    EvalCase("TE_04", "te", "అమీర్‌పేట నుండి ఎంజీబీఎస్ కు మెట్రో మార్గం", "find_routes", "ok", "HYD_AMEERPET", "HYD_MGBS"),
    EvalCase("TE_05", "te", "లింగంపల్లి ఎంఎంటీఎస్ నుండి నాంపల్లి ఎలా వెళ్ళాలి?", "find_routes", "ok", "HYD_LINGAMPALLY", "HYD_NAMPALLY_RLY"),
    EvalCase("TE_06", "te", "చౌకైన మార్గం ఏది?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY", context_seed={"last_origin": "HYD_MIYAPUR", "last_destination": "HYD_SEC_RLY"}),
    EvalCase("TE_07", "te", "మెట్రో టికెట్ ఎలా తీసుకోవాలి?", "get_ticketing", None, must_contain_any=("QR", "టికెట్")),
    EvalCase("TE_08", "te", "బస్సు పాస్ టికెటింగ్ వివరాలు", "get_ticketing", None, must_contain_any=("TGSRTC", "కండక్టర్", "టికెట్")),
    EvalCase("TE_09", "te", "అమీర్‌పేట స్టేషన్ వివరాలు", "get_stop_info", None, must_contain_any=("Ameerpet", "Metro")),
    EvalCase("TE_10", "te", "నమస్కారం సహాయం కావాలి", None, None, must_contain_any=("స్టాప్", "అడగండి")),

    # --- 10 Hindi Queries ---
    EvalCase("HI_01", "hi", "मियापुर से सिकंदराबाद कैसे जाएं?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY"),
    EvalCase("HI_02", "hi", "हाईटेक सिटी से चारमीनार जाने का रास्ता बताएं", "find_routes", "ok", "HYD_HITEC_CITY", "HYD_CHARMINAR"),
    EvalCase("HI_03", "hi", "गचीबौली से शमशाबाद एयरपोर्ट कैसे जाएं?", "find_routes", "ok", "HYD_GACHIBOWLI", "HYD_RGIA_AIRPORT"),
    EvalCase("HI_04", "hi", "अमीरपेट से एमजीबीएस मेट्रो मार्ग", "find_routes", "ok", "HYD_AMEERPET", "HYD_MGBS"),
    EvalCase("HI_05", "hi", "मेहदीपट्नम से एलबी नगर कैसे जाएं?", "find_routes", "ok", "HYD_MEHDIPATNAM", "HYD_LB_NAGAR"),
    EvalCase("HI_06", "hi", "सबसे सस्ता रास्ता कौन सा है?", "find_routes", "ok", "HYD_MIYAPUR", "HYD_SEC_RLY", context_seed={"last_origin": "HYD_MIYAPUR", "last_destination": "HYD_SEC_RLY"}),
    EvalCase("HI_07", "hi", "मेट्रो टिकट कैसे खरीदें?", "get_ticketing", None, must_contain_any=("QR", "टिकट")),
    EvalCase("HI_08", "hi", "एमएमटीएस ट्रेन टिकट कैसे लें?", "get_ticketing", None, must_contain_any=("UTS", "टिकट")),
    EvalCase("HI_09", "hi", "अमीरपेट स्टेशन की जानकारी दें", "get_stop_info", None, must_contain_any=("Ameerpet", "Metro")),
    EvalCase("HI_10", "hi", "नमस्ते मदद चाहिए", None, None, must_contain_any=("स्टॉप", "पूछें")),
]


async def run_evaluation(use_live_gemini: bool = False) -> dict[str, Any]:
    """Execute all 30 multilingual queries and compute actual measured accuracy."""
    db = InMemoryAsyncDatabase()
    await seed_database(db)

    results: list[dict[str, Any]] = []
    by_lang: dict[str, dict[str, int]] = {
        "en": {"total": 0, "passed": 0},
        "te": {"total": 0, "passed": 0},
        "hi": {"total": 0, "passed": 0},
    }

    for case in EVAL_30_CASES:
        res = await run_chat_turn(
            db=db,
            message=case.query,
            preferred_lang=case.lang,
            session_context=case.context_seed,
            force_fallback=not use_live_gemini,
        )
        tools_called = [t["tool"] for t in res["trust_trace"]]
        plan = res.get("plan")

        checks = {
            "language_ok": res["language"] == case.lang,
            "tool_ok": (case.expected_tool is None and len(tools_called) == 0)
            or (case.expected_tool in tools_called),
            "status_ok": True if case.expected_status is None else (plan is not None and plan["status"] == case.expected_status),
            "origin_ok": True if case.expected_origin is None else (plan is not None and plan.get("origin", {}).get("stop_id") == case.expected_origin),
            "dest_ok": True if case.expected_dest is None else (plan is not None and plan.get("destination", {}).get("stop_id") == case.expected_dest),
            "text_ok": True if not case.must_contain_any else any(tok.lower() in res["reply"].lower() for tok in case.must_contain_any),
            "no_hallucination_ok": True,
        }
        # Anti-hallucination check: if find_routes returned ok, every ₹ amount cited in reply must exist in plan
        if plan and plan["status"] == "ok":
            valid_fares = {f"₹{int(o['total_fare_inr'])}" for o in plan["options"]} | {
                f"₹{int(lg['fare_inr'])}" for o in plan["options"] for lg in o["legs"]
            }
            import re
            cited = set(re.findall(r"₹\d+", res["reply"]))
            checks["no_hallucination_ok"] = cited.issubset(valid_fares)

        passed = all(checks.values())
        by_lang[case.lang]["total"] += 1
        if passed:
            by_lang[case.lang]["passed"] += 1

        results.append(
            {
                "qid": case.qid,
                "lang": case.lang,
                "passed": passed,
                "engine": res["engine"],
                "tools_called": tools_called,
                "checks": checks,
            }
        )

    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    summary = {
        "total_queries": total,
        "passed": passed_count,
        "overall_accuracy_pct": round(100.0 * passed_count / total, 1),
        "by_language": {
            lang: {
                **vals,
                "accuracy_pct": round(100.0 * vals["passed"] / vals["total"], 1),
            }
            for lang, vals in by_lang.items()
        },
        "zero_hallucination_passed": sum(1 for r in results if r["checks"]["no_hallucination_ok"]),
        "cases": results,
    }
    return summary


def test_eval_30_multilingual_benchmark() -> None:
    """Assert 30-query benchmark runs cleanly and write real results JSON artifact."""
    summary = asyncio.run(run_evaluation(use_live_gemini=False))
    assert summary["total_queries"] == 30
    assert summary["zero_hallucination_passed"] == 30
    assert summary["overall_accuracy_pct"] >= 90.0

    out_path = BACKEND_DIR.parent / "docs" / "eval_30_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    report = asyncio.run(run_evaluation(use_live_gemini=False))
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
