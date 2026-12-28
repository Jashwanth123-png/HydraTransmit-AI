# Prometheus & Grafana Monitoring — HydraTransit AI

Prometheus + Grafana observability is pre-wired into this repository covering all **7 Gen AI monitoring parameters**:

1. **API Requests** (`hydratransit_http_requests_total`, `hydratransit_chat_queries_total`)
2. **Response Time** (`hydratransit_http_request_duration_seconds`, `hydratransit_chat_response_duration_seconds`)
3. **Error Rate** (`hydratransit_http_errors_total`, `hydratransit_llm_errors_total`)
4. **CPU Usage** (`hydratransit_process_cpu_percent`, `hydratransit_process_cpu_seconds_total`)
5. **Memory Usage** (`hydratransit_process_memory_rss_bytes`, `hydratransit_process_memory_percent`)
6. **RAG / Grounded Tool Performance** (`hydratransit_rag_tool_calls_total`, `hydratransit_rag_tool_duration_seconds`, `hydratransit_rag_records_retrieved_total`, `hydratransit_rag_grounded_responses_total`)
7. **LLM API Usage & Estimated Cost** (`hydratransit_llm_requests_total`, `hydratransit_llm_tokens_total`, `hydratransit_llm_estimated_cost_usd_total`)

Live backend endpoints:
- Prometheus metrics: `/metrics`
- JSON snapshot: `/api/monitoring/summary`

## Option 1: Docker Compose (Local Backend on Port 8001)
```powershell
# Terminal 1 — Start backend
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# Terminal 2 — Start Prometheus (:9090) + Grafana (:3000)
docker compose -f monitoring/docker-compose.yml up -d
```

## Option 2: Docker Compose (Live Render Backend)
```powershell
docker compose -f monitoring/docker-compose.render.yml up -d
```
Scrapes `https://hydratransmit-ai.onrender.com/metrics` every 15s.

## Option 3: Windows Native (No Docker)
1. Download Prometheus (`prometheus-*.windows-amd64.zip`) from https://prometheus.io/download/ and extract to `C:\tools\prometheus`.
2. Download Grafana OSS (Windows `.msi` or `.zip`) from https://grafana.com/grafana/download?platform=windows.
3. Run Prometheus:
   ```powershell
   cd C:\tools\prometheus\prometheus-*
   # For LIVE Render backend:
   .\prometheus.exe --config.file="c:\Users\kakum\Downloads\Gen-AI\monitoring\prometheus-render.yml"
   # OR for LOCAL backend (127.0.0.1:8001):
   .\prometheus.exe --config.file="c:\Users\kakum\Downloads\Gen-AI\monitoring\prometheus-windows.yml"
   ```
4. Open Grafana at **http://localhost:3000** (`admin` / `admin`).
5. Add data source **Prometheus** with URL **`http://localhost:9090`** → **Save & test**.
6. Go to **Dashboards → New → Import** → upload `monitoring/grafana/dashboards/hydratransit_monitoring.json`.

## Stop Docker Monitoring Stack
```powershell
# Local stack
docker compose -f monitoring/docker-compose.yml down
# Render stack
docker compose -f monitoring/docker-compose.render.yml down
```

## Verify URLs
- **Prometheus Targets**: http://localhost:9090/targets *(confirm status `UP`)*
- **Grafana Dashboard**: http://localhost:3000 → **Dashboards → HydraTransit AI → HydraTransit AI — Gen AI & Backend Monitoring**
- **Local Metrics**: http://127.0.0.1:8001/metrics
- **Render Metrics**: https://hydratransmit-ai.onrender.com/metrics
