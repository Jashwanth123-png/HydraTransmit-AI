"""Prometheus & Grafana monitoring metrics covering all 7 Gen AI observability parameters."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

import psutil
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from app.config import ROOT_DIR

_PROCESS = psutil.Process(os.getpid())
# Prime CPU percent calculation once so subsequent scrapes return meaningful non-zero deltas
_PROCESS.cpu_percent(interval=None)

_LOCK = threading.Lock()
_IN_MEM_SUMMARY: dict[str, Any] = {
    "started_at": time.time(),
    "api_requests_total": 0,
    "api_errors_4xx": 0,
    "api_errors_5xx": 0,
    "chat_queries_total": 0,
    "chat_by_language": {},
    "chat_by_engine": {},
    "api_durations_ms": [],
    "chat_durations_ms": [],
    "rag_tool_calls_total": 0,
    "rag_records_retrieved_total": 0,
    "rag_tool_durations_ms": [],
    "rag_by_tool": {},
    "grounded_responses": 0,
    "ungrounded_responses": 0,
    "llm_requests_total": 0,
    "llm_errors_total": 0,
    "llm_prompt_tokens": 0,
    "llm_completion_tokens": 0,
    "llm_total_tokens": 0,
    "llm_estimated_cost_usd": 0.0,
    "llm_by_model": {},
}

# Published paid-tier token pricing (USD per 1M tokens); AI Studio Free Tier is $0 within quota.
_MODEL_PRICING_PER_1M: list[tuple[str, tuple[float, float]]] = [
    ("flash-lite", (0.10, 0.40)),
    ("2.5-flash", (0.30, 2.50)),
    ("flash", (0.30, 2.50)),
    ("2.5-pro", (1.25, 10.00)),
]

# 1. API Requests
HTTP_REQUESTS_TOTAL = Counter(
    "hydratransit_http_requests_total",
    "Total API HTTP requests received by HydraTransit AI.",
    ["method", "path", "status"],
)
CHAT_QUERIES_TOTAL = Counter(
    "hydratransit_chat_queries_total",
    "Total conversational transit questions submitted to /api/chat.",
    ["language", "engine"],
)

# 2. Response Time
HTTP_REQUEST_DURATION = Histogram(
    "hydratransit_http_request_duration_seconds",
    "HTTP API response latency in seconds.",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0),
)
CHAT_RESPONSE_DURATION = Histogram(
    "hydratransit_chat_response_duration_seconds",
    "End-to-end time taken to answer a chat question in seconds.",
    ["engine"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 25.0),
)

# 3. Error Rate
HTTP_ERRORS_TOTAL = Counter(
    "hydratransit_http_errors_total",
    "Total failed HTTP API requests grouped by status class (4xx/5xx).",
    ["method", "path", "status_class"],
)
LLM_ERRORS_TOTAL = Counter(
    "hydratransit_llm_errors_total",
    "Total failed Gemini LLM API calls before fallback.",
    ["model", "error_type"],
)

# 4. CPU Usage (cross-platform via psutil; works on Windows & Linux Docker)
PROCESS_CPU_PERCENT = Gauge(
    "hydratransit_process_cpu_percent",
    "Backend Python process CPU utilization percentage.",
)
PROCESS_CPU_SECONDS_TOTAL = Gauge(
    "hydratransit_process_cpu_seconds_total",
    "Cumulative user+system CPU time consumed by the backend process in seconds.",
)

# 5. Memory Usage
PROCESS_MEMORY_RSS_BYTES = Gauge(
    "hydratransit_process_memory_rss_bytes",
    "Resident Set Size (RAM) consumed by the backend process in bytes.",
)
PROCESS_MEMORY_PERCENT = Gauge(
    "hydratransit_process_memory_percent",
    "Percentage of total system RAM consumed by the backend process.",
)

# 6. RAG / Grounded Tool Retrieval Performance
RAG_TOOL_CALLS_TOTAL = Counter(
    "hydratransit_rag_tool_calls_total",
    "Total grounded MongoDB retrieval tool calls invoked by AI agent or fallback.",
    ["tool_name", "status"],
)
RAG_TOOL_DURATION = Histogram(
    "hydratransit_rag_tool_duration_seconds",
    "Retrieval latency for grounded database tool calls in seconds.",
    ["tool_name"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)
RAG_RECORDS_RETRIEVED_TOTAL = Counter(
    "hydratransit_rag_records_retrieved_total",
    "Total MongoDB records retrieved and cited in Trust traces.",
    ["tool_name"],
)
RAG_GROUNDED_RESPONSES_TOTAL = Counter(
    "hydratransit_rag_grounded_responses_total",
    "Chat responses grounded with at least one verified DB record (grounded=true/false).",
    ["engine", "grounded"],
)
EVAL_ACCURACY_PCT = Gauge(
    "hydratransit_eval_accuracy_pct",
    "Latest offline 30-query multilingual evaluation accuracy percentage.",
)
EVAL_ZERO_HALLUCINATION_PASSED = Gauge(
    "hydratransit_eval_zero_hallucination_passed",
    "Number of queries passing zero-hallucination check in latest evaluation.",
)

# 7. LLM API Usage (tokens & estimated cost)
LLM_REQUESTS_TOTAL = Counter(
    "hydratransit_llm_requests_total",
    "Total Gemini LLM API requests executed.",
    ["model", "status"],
)
LLM_TOKENS_TOTAL = Counter(
    "hydratransit_llm_tokens_total",
    "Cumulative Gemini API tokens consumed by token_type (prompt/completion/total).",
    ["model", "token_type"],
)
LLM_ESTIMATED_COST_USD_TOTAL = Counter(
    "hydratransit_llm_estimated_cost_usd_total",
    "Estimated paid-tier Gemini API cost in USD (AI Studio free tier is $0 within quota).",
    ["model"],
)


def _append_bounded(lst: list[float], val: float, limit: int = 500) -> None:
    lst.append(val)
    if len(lst) > limit:
        del lst[:-limit]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def estimate_llm_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate paid-tier USD cost for a Gemini model call using published per-1M token rates."""
    model_lower = (model or "").lower()
    in_rate, out_rate = 0.30, 2.50  # Default to Gemini 2.5 Flash standard rates
    for prefix, rates in _MODEL_PRICING_PER_1M:
        if prefix in model_lower:
            in_rate, out_rate = rates
            break
    return (max(0, prompt_tokens) * in_rate + max(0, completion_tokens) * out_rate) / 1_000_000.0


def record_http_request(method: str, path: str, status_code: int, duration_seconds: float) -> None:
    """Record API request count, latency, and error class metrics."""
    status_str = str(status_code)
    HTTP_REQUESTS_TOTAL.labels(method=method, path=path, status=status_str).inc()
    HTTP_REQUEST_DURATION.labels(method=method, path=path).observe(max(0.0, duration_seconds))
    if status_code >= 400:
        status_class = "5xx" if status_code >= 500 else "4xx"
        HTTP_ERRORS_TOTAL.labels(method=method, path=path, status_class=status_class).inc()

    with _LOCK:
        _IN_MEM_SUMMARY["api_requests_total"] += 1
        _append_bounded(_IN_MEM_SUMMARY["api_durations_ms"], round(duration_seconds * 1000.0, 2))
        if 400 <= status_code < 500:
            _IN_MEM_SUMMARY["api_errors_4xx"] += 1
        elif status_code >= 500:
            _IN_MEM_SUMMARY["api_errors_5xx"] += 1


def record_rag_tool_call(tool_name: str, status: str, latency_ms: float, records_count: int) -> None:
    """Record grounded MongoDB tool retrieval (RAG layer) metrics."""
    dur_sec = max(0.0, latency_ms / 1000.0)
    RAG_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status=status).inc()
    RAG_TOOL_DURATION.labels(tool_name=tool_name).observe(dur_sec)
    if records_count > 0:
        RAG_RECORDS_RETRIEVED_TOTAL.labels(tool_name=tool_name).inc(records_count)

    with _LOCK:
        _IN_MEM_SUMMARY["rag_tool_calls_total"] += 1
        _IN_MEM_SUMMARY["rag_records_retrieved_total"] += max(0, records_count)
        _append_bounded(_IN_MEM_SUMMARY["rag_tool_durations_ms"], round(latency_ms, 2))
        _IN_MEM_SUMMARY["rag_by_tool"][tool_name] = _IN_MEM_SUMMARY["rag_by_tool"].get(tool_name, 0) + 1


def record_chat_turn(language: str, engine: str, duration_seconds: float, grounded: bool) -> None:
    """Record end-to-end chat turn volume, latency, and grounding status."""
    CHAT_QUERIES_TOTAL.labels(language=language, engine=engine).inc()
    CHAT_RESPONSE_DURATION.labels(engine=engine).observe(max(0.0, duration_seconds))
    RAG_GROUNDED_RESPONSES_TOTAL.labels(engine=engine, grounded="true" if grounded else "false").inc()

    with _LOCK:
        _IN_MEM_SUMMARY["chat_queries_total"] += 1
        _IN_MEM_SUMMARY["chat_by_language"][language] = _IN_MEM_SUMMARY["chat_by_language"].get(language, 0) + 1
        _IN_MEM_SUMMARY["chat_by_engine"][engine] = _IN_MEM_SUMMARY["chat_by_engine"].get(engine, 0) + 1
        _append_bounded(_IN_MEM_SUMMARY["chat_durations_ms"], round(duration_seconds * 1000.0, 2))
        if grounded:
            _IN_MEM_SUMMARY["grounded_responses"] += 1
        else:
            _IN_MEM_SUMMARY["ungrounded_responses"] += 1


def record_llm_usage(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    status: str = "ok",
) -> None:
    """Record Gemini LLM call counts, token usage, and estimated USD cost."""
    model_name = model or "unknown"
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = max(0, int(total_tokens or (p_tok + c_tok)))
    cost = estimate_llm_cost_usd(model_name, p_tok, c_tok)

    LLM_REQUESTS_TOTAL.labels(model=model_name, status=status).inc()
    if p_tok:
        LLM_TOKENS_TOTAL.labels(model=model_name, token_type="prompt").inc(p_tok)
    if c_tok:
        LLM_TOKENS_TOTAL.labels(model=model_name, token_type="completion").inc(c_tok)
    if t_tok:
        LLM_TOKENS_TOTAL.labels(model=model_name, token_type="total").inc(t_tok)
    if cost > 0:
        LLM_ESTIMATED_COST_USD_TOTAL.labels(model=model_name).inc(cost)

    with _LOCK:
        _IN_MEM_SUMMARY["llm_requests_total"] += 1
        _IN_MEM_SUMMARY["llm_prompt_tokens"] += p_tok
        _IN_MEM_SUMMARY["llm_completion_tokens"] += c_tok
        _IN_MEM_SUMMARY["llm_total_tokens"] += t_tok
        _IN_MEM_SUMMARY["llm_estimated_cost_usd"] += cost
        _IN_MEM_SUMMARY["llm_by_model"][model_name] = _IN_MEM_SUMMARY["llm_by_model"].get(model_name, 0) + 1


def record_llm_error(model: str, error_type: str) -> None:
    """Record a failed Gemini LLM API invocation."""
    model_name = model or "unknown"
    err = error_type or "Exception"
    LLM_ERRORS_TOTAL.labels(model=model_name, error_type=err).inc()
    LLM_REQUESTS_TOTAL.labels(model=model_name, status="error").inc()
    with _LOCK:
        _IN_MEM_SUMMARY["llm_errors_total"] += 1


def _refresh_eval_metrics() -> dict[str, Any]:
    eval_path = ROOT_DIR / "docs" / "eval_30_results.json"
    if not eval_path.exists():
        return {}
    try:
        raw = json.loads(eval_path.read_text(encoding="utf-8"))
        acc = float(raw.get("overall_accuracy_pct", 0.0))
        zh = int(raw.get("zero_hallucination_passed", 0))
        EVAL_ACCURACY_PCT.set(acc)
        EVAL_ZERO_HALLUCINATION_PASSED.set(zh)
        return {
            "overall_accuracy_pct": acc,
            "zero_hallucination_passed": zh,
            "total_queries": int(raw.get("total_queries", 30)),
        }
    except Exception:
        return {}


def update_system_metrics() -> dict[str, float]:
    """Refresh live cross-platform CPU and RAM gauges using psutil."""
    cpu_pct = float(_PROCESS.cpu_percent(interval=None))
    cpu_times = _PROCESS.cpu_times()
    cpu_secs = float(getattr(cpu_times, "user", 0.0) + getattr(cpu_times, "system", 0.0))
    mem_info = _PROCESS.memory_info()
    rss_bytes = float(mem_info.rss)
    mem_pct = float(_PROCESS.memory_percent())

    PROCESS_CPU_PERCENT.set(cpu_pct)
    PROCESS_CPU_SECONDS_TOTAL.set(cpu_secs)
    PROCESS_MEMORY_RSS_BYTES.set(rss_bytes)
    PROCESS_MEMORY_PERCENT.set(mem_pct)
    _refresh_eval_metrics()

    return {
        "cpu_percent": round(cpu_pct, 2),
        "cpu_seconds_total": round(cpu_secs, 3),
        "memory_rss_mb": round(rss_bytes / (1024 * 1024), 2),
        "memory_percent": round(mem_pct, 2),
    }


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Return Prometheus text exposition payload after refreshing system gauges."""
    update_system_metrics()
    return generate_latest(), CONTENT_TYPE_LATEST


def get_monitoring_summary() -> dict[str, Any]:
    """Return a JSON summary of all 7 Grafana monitoring parameters for inspection/UI."""
    sys_stats = update_system_metrics()
    eval_stats = _refresh_eval_metrics()
    with _LOCK:
        total_req = _IN_MEM_SUMMARY["api_requests_total"]
        err_4xx = _IN_MEM_SUMMARY["api_errors_4xx"]
        err_5xx = _IN_MEM_SUMMARY["api_errors_5xx"]
        total_err = err_4xx + err_5xx
        grounded = _IN_MEM_SUMMARY["grounded_responses"]
        ungrounded = _IN_MEM_SUMMARY["ungrounded_responses"]
        total_chat = grounded + ungrounded

        return {
            "uptime_seconds": round(time.time() - _IN_MEM_SUMMARY["started_at"], 1),
            "api_requests": {
                "total_http_requests": total_req,
                "chat_queries_total": _IN_MEM_SUMMARY["chat_queries_total"],
                "chat_by_language": dict(_IN_MEM_SUMMARY["chat_by_language"]),
                "chat_by_engine": dict(_IN_MEM_SUMMARY["chat_by_engine"]),
            },
            "response_time_ms": {
                "http_avg_ms": round(sum(_IN_MEM_SUMMARY["api_durations_ms"]) / len(_IN_MEM_SUMMARY["api_durations_ms"]), 2)
                if _IN_MEM_SUMMARY["api_durations_ms"] else 0.0,
                "http_p50_ms": _percentile(_IN_MEM_SUMMARY["api_durations_ms"], 50),
                "http_p95_ms": _percentile(_IN_MEM_SUMMARY["api_durations_ms"], 95),
                "chat_avg_ms": round(sum(_IN_MEM_SUMMARY["chat_durations_ms"]) / len(_IN_MEM_SUMMARY["chat_durations_ms"]), 2)
                if _IN_MEM_SUMMARY["chat_durations_ms"] else 0.0,
                "chat_p95_ms": _percentile(_IN_MEM_SUMMARY["chat_durations_ms"], 95),
            },
            "error_rate": {
                "errors_4xx": err_4xx,
                "errors_5xx": err_5xx,
                "total_errors": total_err,
                "error_rate_pct": round((total_err / total_req) * 100.0, 2) if total_req > 0 else 0.0,
                "llm_errors_total": _IN_MEM_SUMMARY["llm_errors_total"],
            },
            "cpu_usage": {
                "process_cpu_percent": sys_stats["cpu_percent"],
                "process_cpu_seconds_total": sys_stats["cpu_seconds_total"],
            },
            "memory_usage": {
                "process_rss_mb": sys_stats["memory_rss_mb"],
                "process_memory_percent": sys_stats["memory_percent"],
            },
            "rag_performance": {
                "tool_calls_total": _IN_MEM_SUMMARY["rag_tool_calls_total"],
                "records_retrieved_total": _IN_MEM_SUMMARY["rag_records_retrieved_total"],
                "avg_retrieval_ms": round(sum(_IN_MEM_SUMMARY["rag_tool_durations_ms"]) / len(_IN_MEM_SUMMARY["rag_tool_durations_ms"]), 2)
                if _IN_MEM_SUMMARY["rag_tool_durations_ms"] else 0.0,
                "p95_retrieval_ms": _percentile(_IN_MEM_SUMMARY["rag_tool_durations_ms"], 95),
                "by_tool": dict(_IN_MEM_SUMMARY["rag_by_tool"]),
                "grounded_responses": grounded,
                "ungrounded_responses": ungrounded,
                "grounding_rate_pct": round((grounded / total_chat) * 100.0, 2) if total_chat > 0 else 0.0,
                "eval_benchmark": eval_stats,
            },
            "llm_api_usage": {
                "requests_total": _IN_MEM_SUMMARY["llm_requests_total"],
                "errors_total": _IN_MEM_SUMMARY["llm_errors_total"],
                "prompt_tokens": _IN_MEM_SUMMARY["llm_prompt_tokens"],
                "completion_tokens": _IN_MEM_SUMMARY["llm_completion_tokens"],
                "total_tokens": _IN_MEM_SUMMARY["llm_total_tokens"],
                "estimated_paid_tier_cost_usd": round(_IN_MEM_SUMMARY["llm_estimated_cost_usd"], 6),
                "cost_note": "Estimated using published Gemini paid-tier per-1M token rates; Google AI Studio free tier is $0 within quota.",
                "by_model": dict(_IN_MEM_SUMMARY["llm_by_model"]),
            },
        }
