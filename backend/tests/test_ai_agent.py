"""Phase 5 tests for AI tool calling, Trust traces, multilingual fallback, follow-ups, and chat rate limiting."""

from __future__ import annotations

from types import SimpleNamespace
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.ai import agent as agent_module
from app.ai.agent import run_chat_turn
from app.ai.tools import GroundedTransitTools, TrustRecorder
from app.config import get_settings
from app.db.client import get_db
from app.db.seed import seed_database
from app.main import create_app
from app.security.rate_limit import rate_limiter
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.fixture
async def seeded_db() -> InMemoryAsyncDatabase:
    db = InMemoryAsyncDatabase()
    await seed_database(db)
    return db


@pytest.mark.asyncio
async def test_grounded_tools_and_trust_recorder(seeded_db: InMemoryAsyncDatabase) -> None:
    rec = TrustRecorder()
    tools = GroundedTransitTools(seeded_db, rec)

    r1 = await tools.find_routes("Miyapur", "Ameerpet")
    assert r1["status"] == "ok"
    assert r1["options"][0]["total_fare_inr"] == 25.0

    r2 = await tools.get_fare("metro", stops_count=5, use_smart_card=True)
    assert r2["base_fare_inr"] == 25.0
    assert r2["final_fare_inr"] == 22.0

    r3 = await tools.get_stop_info("Ameerpet")
    assert r3["found"] is True
    assert r3["stop"]["stop_id"] == "HYD_AMEERPET"

    r4 = await tools.get_ticketing("metro")
    assert r4["count"] == 1

    assert [t["tool"] for t in rec.traces] == ["find_routes", "get_fare", "get_stop_info", "get_ticketing"]
    assert "HYD_AMEERPET" in rec.traces[0]["record_ids"]
    assert "FARE_METRO_STD" in rec.traces[1]["record_ids"]
    assert "TKT_METRO" in rec.traces[3]["record_ids"]


@pytest.mark.asyncio
async def test_multilingual_chat_followup_and_edge_cases(seeded_db: InMemoryAsyncDatabase) -> None:
    # Turn 1: English initial route
    res1 = await run_chat_turn(
        seeded_db,
        "How do I go from Miyapur to Secunderabad?",
        preferred_lang="en",
        force_fallback=True,
    )
    assert res1["engine"] == "deterministic_fallback"
    assert res1["plan"] is not None
    assert res1["plan"]["status"] == "ok"
    assert res1["trust_trace"][0]["tool"] == "find_routes"

    # Turn 2: Follow-up reusing context ("cheapest?")
    res2 = await run_chat_turn(
        seeded_db,
        "What is the cheapest option?",
        preferred_lang="en",
        session_context=res1["session_context"],
        force_fallback=True,
    )
    assert res2["plan"] is not None
    assert res2["plan"]["origin"]["stop_id"] == "HYD_MIYAPUR"
    assert res2["plan"]["destination"]["stop_id"] == "HYD_SEC_RLY"
    assert "₹15" in res2["reply"]

    # Telugu query
    res_te = await run_chat_turn(
        seeded_db,
        "మియాపూర్ నుండి సికింద్రాబాద్ ఎలా వెళ్ళాలి?",
        preferred_lang="te",
        force_fallback=True,
    )
    assert res_te["language"] == "te"
    assert res_te["plan"] is not None and res_te["plan"]["status"] == "ok"

    # Hindi query
    res_hi = await run_chat_turn(
        seeded_db,
        "मियापुर से चारमीनार कैसे जाएं?",
        preferred_lang="hi",
        force_fallback=True,
    )
    assert res_hi["language"] == "hi"
    assert res_hi["plan"] is not None and res_hi["plan"]["status"] == "ok"

    # Unknown stop query must NOT hallucinate routes
    res_unk = await run_chat_turn(
        seeded_db,
        "How do I go from Atlantis to Secunderabad?",
        preferred_lang="en",
        force_fallback=True,
    )
    assert res_unk["plan"]["status"] == "unknown_stop"
    assert "Could not find" in res_unk["reply"]

    # Unclear query
    res_unclear = await run_chat_turn(
        seeded_db,
        "hello there",
        preferred_lang="en",
        force_fallback=True,
    )
    assert res_unclear["plan"] is None
    assert "couldn't identify" in res_unclear["reply"].lower()


@pytest.mark.asyncio
async def test_gemini_tool_calling_loop_with_mocked_sdk(
    seeded_db: InMemoryAsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key-123456")
    get_settings.cache_clear()

    calls = {"count": 0}

    class FakeModels:
        async def generate_content(self, model, contents, config):
            calls["count"] += 1
            if calls["count"] == 1:
                return SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            name="find_routes",
                            args={"from_stop": "Miyapur", "to_stop": "Ameerpet"},
                        )
                    ],
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    text="",
                )
            return SimpleNamespace(
                function_calls=None,
                candidates=[],
                text="Take Metro Red Line from Miyapur to Ameerpet (~20 mins, ₹25). Sample data - verify before travel.",
            )

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.aio = SimpleNamespace(models=FakeModels())

    monkeypatch.setattr(agent_module.genai, "Client", FakeClient)

    res = await run_chat_turn(seeded_db, "Miyapur to Ameerpet", preferred_lang="en")
    assert res["engine"] == "gemini"
    assert res["plan"] is not None and res["plan"]["status"] == "ok"
    assert res["trust_trace"][0]["tool"] == "find_routes"
    assert "Metro Red Line" in res["reply"]
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_chat_endpoint_session_and_rate_limit(
    seeded_db: InMemoryAsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_CHAT_PER_MIN", "3")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    rate_limiter.reset()

    app = create_app()

    async def override_db():
        return seeded_db

    app.dependency_overrides[get_db] = override_db
    anon_id = str(uuid.uuid4())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for _ in range(3):
            r = await client.post(
                "/api/chat",
                headers={"X-Anon-Id": anon_id},
                json={"message": "How to buy metro ticket?", "language": "en", "session_id": "s1"},
            )
            assert r.status_code == 200
            assert r.json()["trust_trace"][0]["tool"] == "get_ticketing"

        blocked = await client.post(
            "/api/chat",
            headers={"X-Anon-Id": anon_id},
            json={"message": "Another message", "language": "en", "session_id": "s1"},
        )
        assert blocked.status_code == 429

    get_settings.cache_clear()
    rate_limiter.reset()
