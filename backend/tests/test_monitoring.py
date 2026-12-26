"""Tests for Prometheus /metrics exposition, /api/monitoring/summary, RAG metrics, and LLM token/cost tracking."""

from __future__ import annotations

from types import SimpleNamespace
import pytest
from httpx import ASGITransport, AsyncClient

from app.ai import agent as agent_mod
from app.config import get_settings
from app.db.client import get_db
from app.db.seed import seed_database
from app.main import create_app
from app.monitoring import estimate_llm_cost_usd
from app.security.rate_limit import rate_limiter
from tests.in_memory_db import InMemoryAsyncDatabase


@pytest.mark.asyncio
async def test_metrics_and_summary_cover_all_7_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    rate_limiter.reset()

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    app = create_app()

    async def override_db():
        return db

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Generate real API traffic: success, chat (triggers RAG tool retrieval), and 404/422 error
        assert (await client.get("/api/health")).status_code == 200
        assert (await client.post("/api/plan", json={"from_stop": "Miyapur", "to_stop": "Ameerpet"})).status_code == 200
        chat_res = await client.post(
            "/api/chat",
            json={"message": "How to go from Miyapur to Secunderabad?", "language": "en", "session_id": "mon-test"},
        )
        assert chat_res.status_code == 200
        assert (await client.get("/api/does-not-exist")).status_code == 404

        metrics_res = await client.get("/metrics")
        assert metrics_res.status_code == 200
        body = metrics_res.text
        for metric_name in (
            "hydratransit_http_requests_total",
            "hydratransit_http_request_duration_seconds",
            "hydratransit_http_errors_total",
            "hydratransit_process_cpu_percent",
            "hydratransit_process_memory_rss_bytes",
            "hydratransit_rag_tool_calls_total",
            "hydratransit_rag_grounded_responses_total",
            "hydratransit_chat_queries_total",
        ):
            assert metric_name in body, f"Missing Prometheus metric: {metric_name}"

        summary_res = await client.get("/api/monitoring/summary")
        assert summary_res.status_code == 200
        s = summary_res.json()
        assert s["api_requests"]["total_http_requests"] >= 4
        assert s["api_requests"]["chat_queries_total"] >= 1
        assert s["response_time_ms"]["http_avg_ms"] >= 0.0
        assert s["error_rate"]["errors_4xx"] >= 1
        assert s["memory_usage"]["process_rss_mb"] > 0
        assert s["rag_performance"]["tool_calls_total"] >= 1
        assert s["rag_performance"]["records_retrieved_total"] >= 1
        assert "llm_api_usage" in s


def test_estimate_llm_cost_usd() -> None:
    flash_cost = estimate_llm_cost_usd("gemini-2.5-flash", 1_000_000, 1_000_000)
    assert abs(flash_cost - 2.80) < 1e-6
    lite_cost = estimate_llm_cost_usd("gemini-2.5-flash-lite", 1_000_000, 1_000_000)
    assert abs(lite_cost - 0.50) < 1e-6


@pytest.mark.asyncio
async def test_gemini_usage_metadata_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-valid-key-123456")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    get_settings.cache_clear()

    class FakeModels:
        async def generate_content(self, **kwargs):
            return SimpleNamespace(
                function_calls=None,
                text="Sample grounded reply.",
                candidates=[],
                usage_metadata=SimpleNamespace(
                    prompt_token_count=200,
                    candidates_token_count=100,
                    total_token_count=300,
                ),
            )

    class FakeClient:
        def __init__(self, api_key: str):
            self.aio = SimpleNamespace(models=FakeModels())

    monkeypatch.setattr(agent_mod.genai, "Client", FakeClient)

    db = InMemoryAsyncDatabase()
    await seed_database(db)
    res = await agent_mod.run_chat_turn(db=db, message="Hello", preferred_lang="en")
    assert res["engine"] == "gemini"

    from app.monitoring import get_monitoring_summary
    summary = get_monitoring_summary()
    assert summary["llm_api_usage"]["prompt_tokens"] >= 200
    assert summary["llm_api_usage"]["completion_tokens"] >= 100
    assert summary["llm_api_usage"]["total_tokens"] >= 300
    assert summary["llm_api_usage"]["estimated_paid_tier_cost_usd"] > 0

    get_settings.cache_clear()
