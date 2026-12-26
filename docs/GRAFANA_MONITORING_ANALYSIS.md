# HydraTransit AI — Grafana & Prometheus Monitoring Analysis

This document analyses the **7 requested Gen AI monitoring parameters** for **HydraTransit AI** using real Prometheus instrumentation (`backend/app/monitoring.py`) and an auto-provisioned **Prometheus + Grafana** stack (`monitoring/`).

> **Environment Note**: Docker Desktop, Prometheus, and Grafana CLI binaries are **not currently installed** on this Windows machine, so live Grafana UI screenshots cannot be captured here yet. The FastAPI app exposes live Prometheus metrics at `GET /metrics` and a structured JSON snapshot at `GET /api/monitoring/summary`. Once Docker Desktop is installed, run `docker compose -f monitoring/docker-compose.yml up -d` to open the pre-built Grafana dashboard immediately.

---

## Measured Results (Offline Sandbox 18-Request + 10-Query Chat Run)

Measurements were collected directly from `GET /api/monitoring/summary` on `hydratransit-ai` (in-memory DB seeded with the real Hyderabad + India dataset, deterministic fallback mode because outbound internet is blocked inside the sandbox):

| # | Monitoring Parameter | What It Measures in HydraTransit AI | Prometheus Metric(s) / PromQL | Measured Value (Sandbox Run) | Analysis & Insight |
|---|---|---|---|---|---|
| 1 | **API Requests** | Total HTTP API calls & commuter chat queries submitted (by language & engine) | `sum(hydratransit_http_requests_total)`<br>`sum(hydratransit_chat_queries_total)` | **18** HTTP requests<br>**10** chat queries (`en: 6`, `te: 2`, `hi: 2`) | Tracks usage volume across endpoints and confirms balanced multilingual adoption (`EN`, `TE`, `HI`). |
| 2 | **Response Time** | End-to-end API latency & AI answer latency (`p50`/`p95`) | `histogram_quantile(0.95, sum by (le) (rate(hydratransit_http_request_duration_seconds_bucket[5m])))`<br>`histogram_quantile(0.95, sum by (le) (rate(hydratransit_chat_response_duration_seconds_bucket[5m])))` | HTTP avg **9.35 ms** (p50 **6.5 ms**, p95 **19.99 ms**)<br>Chat avg **9.03 ms** (p95 **37.5 ms**) | Sub-40 ms p95 under deterministic routing/fallback. Live Gemini calls typically add external LLM round-trip time (~1–4 s), tracked separately via the `engine="gemini"` label. |
| 3 | **Error Rate** | Failed HTTP requests (`4xx` client vs `5xx` server) & Gemini API failures | `100 * sum(hydratransit_http_errors_total) / clamp_min(sum(hydratransit_http_requests_total), 1)`<br>`sum(hydratransit_llm_errors_total)` | **1** `4xx` (intentional `404` probe), **0** `5xx` (**5.56%** total; **0.0%** server error rate)<br>**0** LLM errors | Clean separation of `4xx` vs `5xx` alerts on real backend crashes without false alarms from user typos. |
| 4 | **CPU Usage** | Backend Python process CPU load (cross-platform via `psutil`) | `hydratransit_process_cpu_percent`<br>`hydratransit_process_cpu_seconds_total` | **1.609 s** cumulative CPU<br>**90.9%** transient startup/burst spike over 0.7 s | High spike reflects initial in-memory seed + 18-request burst; steady-state idle CPU stays low between requests. |
| 5 | **Memory Usage** | Resident Set Size (RAM) consumed by FastAPI + transit graph | `hydratransit_process_memory_rss_bytes / 1024 / 1024`<br>`hydratransit_process_memory_percent` | **94.24 MB** RSS (**0.59%** of system RAM) | Very lightweight footprint — comfortably fits Render Free Tier (512 MB RAM) with large headroom for spikes. |
| 6 | **RAG Performance** | Grounded MongoDB tool retrieval (`find_routes`, `get_fare`, `get_stop_info`, `get_ticketing`), latency, record count & grounding rate | `hydratransit_rag_tool_duration_seconds`<br>`hydratransit_rag_records_retrieved_total`<br>`100 * sum(hydratransit_rag_grounded_responses_total{grounded="true"}) / clamp_min(sum(hydratransit_rag_grounded_responses_total), 1)` | **10** tool calls (`find_routes: 7`, `get_fare: 1`, `get_stop_info: 1`, `get_ticketing: 1`)<br>**189** DB records cited<br>Avg **8.71 ms**, p95 **37.04 ms**<br>**9/10 (90.0%)** grounded* | *The 1 ungrounded response was the intentional `"Atlantis to Mars"` unknown-place query where the agent correctly refused to invent a stop. Offline 30-query benchmark (`docs/eval_30_results.json`): **100.0% (30/30)** accuracy & **30/30** zero-hallucination pass (`en: 10/10`, `te: 10/10`, `hi: 10/10`). |
| 7 | **LLM API Usage** | Gemini `prompt`, `completion`, and `total` tokens (`usage_metadata`) + estimated paid-tier cost | `sum by (token_type) (hydratransit_llm_tokens_total)`<br>`sum(hydratransit_llm_estimated_cost_usd_total)` | **0** live Gemini calls in offline sandbox run *(unit-tested with mocked `usage_metadata`)* | Estimated using published paid-tier rates: `gemini-2.5-flash` **\$0.30/\$2.50** per 1M input/output tokens; `flash-lite` **\$0.10/\$0.40** per 1M. Google AI Studio Free Tier is **\$0** within quota. |

---

## Files Added for Monitoring
- `backend/app/monitoring.py` — Prometheus counters, histograms, gauges, `psutil` CPU/RAM sampler, token cost estimator, and JSON summary builder.
- `backend/app/routers/monitoring.py` — Exposes `GET /metrics` and `GET /api/monitoring/summary`.
- `backend/tests/test_monitoring.py` — Verifies all 7 metric groups, cost calculation, and Gemini `usage_metadata` recording.
- `monitoring/docker-compose.yml` — Launches **Prometheus** (`:9090`) and **Grafana** (`:3000`).
- `monitoring/prometheus.yml` — Scrapes `http://host.docker.internal:8001/metrics` every `5s`.
- `monitoring/grafana/provisioning/` — Auto-provisions Prometheus datasource & dashboards folder.
- `monitoring/grafana/dashboards/hydratransit_monitoring.json` — Pre-built 12-panel Grafana dashboard covering all 7 parameters.

---

## How to Launch Grafana Locally (Windows PowerShell)

1. **Start HydraTransit AI** (Terminal 1):
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
   ```
   Verify live metrics immediately at:
   - `http://127.0.0.1:8001/metrics` *(Prometheus format)*
   - `http://127.0.0.1:8001/api/monitoring/summary` *(JSON snapshot)*

2. **Start Prometheus + Grafana** (Terminal 2, requires Docker Desktop):
   ```powershell
   docker compose -f monitoring/docker-compose.yml up -d
   ```
   - Open **Prometheus**: `http://localhost:9090` (verify target `hydratransit-ai` is `UP`)
   - Open **Grafana**: `http://localhost:3000` (login: `admin` / `admin`, or your `GRAFANA_ADMIN_PASSWORD`) → **Dashboards → HydraTransit AI → HydraTransit AI — Gen AI & Backend Monitoring**.

3. **Generate live traffic** (use the AI Assistant with EN/TE/HI prompts, Route Planner, and Admin Portal) and watch all 7 parameters update every 5 seconds in Grafana!
