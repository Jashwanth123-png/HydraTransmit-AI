# HydraTransit AI — Hyderabad Public Transport Journey Assistant

An AI-powered, **deterministically grounded** multi-modal public transport assistant for **Hyderabad** (Metro Red/Blue/Green Lines, TGSRTC City & Pushpak Airport Buses, MMTS Suburban Rail, and Walking interchanges).

> **Data Notice**: All transit schedules, fares, and stop geometries are **sample data - verify before travel**.

---

## Core Architecture Principle (Zero Hallucination)

- **Deterministic Routing & Fares**: Every route, travel time, wait time, transfer, and INR fare is computed strictly from **MongoDB Atlas** collections using a state-space multi-objective **Dijkstra / diversified k-shortest paths** engine (`backend/app/routing/`).
- **Grounded Gemini Agent**: Gemini (`google-genai` function calling) only understands natural-language queries, invokes the 4 tools (`find_routes`, `get_fare`, `get_stop_info`, `get_ticketing`), explains trade-offs, and translates across **English**, **Telugu (`తెలుగు`)**, and **Hindi (`हिंदी`)**. If Gemini is unavailable, a deterministic multilingual parser guarantees uninterrupted planning.

---

## Project Structure

```text
Gen-AI/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + SPA static serving
│   │   ├── config.py            # Env var configuration
│   │   ├── db/                  # AsyncMongoClient, $jsonSchema + indexes, CSV/JSON seed, GTFS importer
│   │   ├── routing/             # TransitGraph, Dijkstra k-paths, Fare engine, Curated picks
│   │   ├── ai/                  # Gemini tool-calling agent, TrustRecorder, fallback NLP
│   │   ├── security/            # UUIDv4 & regex validators, sliding rate limiter, HMAC admin auth
│   │   └── routers/             # health, transit, chat, user_data, admin
│   ├── data/hyderabad/          # 43 stops, 14 routes, schedules, fares, transfers, ticketing_info
│   ├── tests/                   # pytest suites + 30-query multilingual evaluation
│   └── requirements.txt
├── frontend/                    # React + Vite + Tailwind CSS + Google Maps + QR + Web Speech
├── docs/                        # Architecture, Feature Test Table, Demo Script, Pitch, Eval results
├── Dockerfile                   # Multi-stage Node + Python Render container
├── render.yaml                  # Single Render free web service spec
└── .env.example
```

---

## Local Development Setup

### 1. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your credentials:
```powershell
Copy-Item .env.example .env
```
Required keys in `.env`:
- `MONGODB_URI` — MongoDB Atlas connection string
- `MONGODB_DB` — `hydratransit_ai`
- `GEMINI_API_KEY` — Google AI Studio API key
- `GEMINI_MODEL` — `gemini-2.5-flash`
- `ADMIN_PASSWORD` — Strong password for the Admin Portal
- `AUTH_SECRET` — Signing secret for commuter user session tokens (auto-generated in `render.yaml`)
- `VITE_GOOGLE_MAPS_API_KEY` — Google Maps Platform browser key (Maps JavaScript API + Places API)
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` — Real SMTP server credentials for Email OTP verification, Smart Journey Reminders, and Disruption Alert emails
- `APP_BASE_URL` — Public URL used in email links (e.g., `http://127.0.0.1:8000` locally or your Render URL)

### Google Maps Platform Setup
1. Create or select a project in [Google Cloud Console](https://console.cloud.google.com/).
2. Enable billing (Google Maps Platform offers a monthly free tier).
3. Enable these APIs under **APIs & Services → Library**:
   - **Maps JavaScript API**
   - **Places API**
   - *(Optional)* **Directions API** (used only for the supplementary overlay toggle; internal MongoDB + Dijkstra routing remains strictly authoritative).
4. Under **APIs & Services → Credentials**, create an **API Key**, restrict it by **HTTP referrers** (e.g., `http://127.0.0.1:8000/*`, `http://localhost:5173/*`, `https://your-app.onrender.com/*`), and restrict it to the enabled APIs above.
5. Add `VITE_GOOGLE_MAPS_API_KEY=<your-key>` to `.env` (or `frontend/.env`) and rebuild `frontend/`.
6. *Without a key*, the planner gracefully displays a clear configuration message and the authoritative DB + Dijkstra route summary without breaking planning.

### Email SMTP Setup (for OTP & Automations)
1. Use any real SMTP provider (e.g., Gmail App Password, Brevo, Resend SMTP, AWS SES, Mailgun).
2. Example Gmail setup: enable 2-Step Verification → generate a 16-character App Password → set:
   ```env
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=your-email@gmail.com
   SMTP_PASSWORD=your-16-char-app-password
   SMTP_FROM_EMAIL=your-email@gmail.com
   SMTP_USE_TLS=true
   APP_BASE_URL=http://127.0.0.1:8000
   ```
3. If SMTP is unconfigured, registration returns HTTP `503` with a clear configuration message instead of pretending an OTP was sent.

### New API Endpoints & Database Changes
- **Auth & Email OTP**:
  - `POST /api/auth/register` — Creates unverified commuter account (`email_verified=false`, hashed 6-digit OTP, 5-min expiry) & sends OTP email.
  - `POST /api/auth/send-otp` & `POST /api/auth/resend-otp` — Resends fresh OTP (60s cooldown, invalidates prior OTP).
  - `POST /api/auth/verify-otp` — Verifies OTP (max 5 attempts, no reuse), activates account, returns JWT.
  - `POST /api/auth/login` — Blocks unverified accounts (`403`).
  - `PUT /api/auth/me` — Supports `email_notifications_enabled` toggle.
- **Notifications & Disruptions**:
  - `GET /api/notifications`, `PATCH /api/notifications/{id}/read`, `POST /api/notifications/read-all`, `DELETE /api/notifications/{id}`
  - `GET /api/disruptions` (public active notices labeled `admin_notice`, `verified_feed`, or `simulated`)
  - `GET/POST /api/admin/disruptions`, `PATCH/DELETE /api/admin/disruptions/{id}`, `POST /api/admin/automations/run`
- **MongoDB Collections & Fields**:
  - New collections: `disruptions`, `notifications` (with `$jsonSchema` validation and indexes).
  - Extended `users` (`email_verified`, `email_notifications_enabled`, `otp_hash`, `otp_expiry`, `otp_attempts`, `last_otp_sent_at`), `journeys` (`departure_at`, `auto_remind`, `remind_10m_enabled`), `reminders` (`offset_mins`, `departure_at`, `kind`, `status`, `sent_at`).

### Two Persistent Smart Automations (Asia/Kolkata)
1. **Smart Journey Reminders**: Saving a journey with `departure_at` and `auto_remind=true` schedules persistent MongoDB reminders at **30 minutes** (and optional **10 minutes**) before departure. A background worker inside FastAPI `lifespan` (every 30s) claims and dispatches due reminders once via Dashboard Notification Centre + SMTP email, expires past reminders, and survives server restarts.
2. **Smart Transport Disruption Alerts**: When an administrator publishes an active disruption (or the worker scans active records), affected upcoming saved journeys are detected automatically, alternative routes are computed with the existing **Dijkstra** engine (with extra time/fare impact), duplicates are prevented via `dedup_key`, and users receive dashboard + email alerts with an **Open Alt on Google Maps** link. No fake live disruption feeds are fabricated.

### 2. Backend Setup & Seed MongoDB Atlas
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.db.seed
```

### 3. Build Frontend & Run Unified Server
```powershell
cd ..\frontend
npm install
npm run build
cd ..\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (or `npm run dev` in `frontend/` for Vite HMR on port `5173`).

### 4. Run Automated Tests & 30-Query Multilingual Benchmark
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m tests.eval_30_queries
```

---

## Click-by-Click Deployment Guide (MongoDB Atlas + GitHub + Render)

### Step A: MongoDB Atlas (Free M0 Cluster)
1. Sign in to [MongoDB Atlas](https://www.mongodb.com/cloud/atlas) and click **Create** -> select **M0 Free** tier -> choose a cloud region (e.g., AWS Mumbai `ap-south-1`).
2. Under **Security -> Database Access**, click **Add New Database User**, choose **Password**, create a username/password, and assign **Read and write to any database**.
3. Under **Security -> Network Access**, click **Add IP Address** -> select **Allow Access from Anywhere** (`0.0.0.0/0`) so Render free dynamic IPs can connect -> click **Confirm**.
4. Click **Database -> Connect -> Drivers**, select **Python**, and copy the SRV URI (`mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority`).
5. Put that URI in `.env` locally and run `python -m app.db.seed` once (the FastAPI startup lifespan also auto-seeds on first boot if `stops` is empty).

### Step B: GitHub Repository
1. Initialize git and verify `.env` is ignored:
   ```powershell
   git init
   git status
   ```
   *(Confirm `.env` does NOT appear in `git status`.)*
2. Create a new repository on [GitHub](https://github.com/new) (e.g., `hydratransit-ai`).
3. Commit and push:
   ```powershell
   git add .
   git commit -m "Initial HydraTransit AI competition build"
   git branch -M main
   git remote add origin https://github.com/<your-username>/hydratransit-ai.git
   git push -u origin main
   ```

### Step C: Render (Single Free Web Service)
1. Log in to [Render](https://dashboard.render.com/) and click **New + -> Blueprint** (or **New + -> Web Service**).
2. Connect your GitHub repository `hydratransit-ai`.
3. If using **Blueprint**, Render reads `render.yaml` automatically (`Docker` runtime, `Free` plan, health check `/api/health`).
   If setting up manually as **Web Service**:
   - **Language / Runtime**: `Docker`
   - **Instance Type**: `Free`
   - **Health Check Path**: `/api/health`
4. Under **Environment Variables**, add the secret values (`sync: false` in `render.yaml`):
   - `MONGODB_URI` = your Atlas SRV URI
   - `MONGODB_DB` = `hydratransit_ai`
   - `GEMINI_API_KEY` = your Gemini API key
   - `GEMINI_MODEL` = `gemini-2.5-flash`
   - `ADMIN_PASSWORD` = your strong admin password
5. Click **Deploy Web Service**. Wait 2–4 minutes for the Docker build (Stage 1 builds `frontend/dist`, Stage 2 launches FastAPI on `$PORT`).
6. Open `https://<your-service>.onrender.com/api/health` to confirm `{"status":"ok","db_connected":true}`, then open the root URL. *(While sleeping on free tier, the app displays a friendly wake-up loading overlay automatically.)*

---

## Competition Deliverables Index
- [Architecture Diagram](docs/ARCHITECTURE.md)
- [Feature-by-Feature Test Table](docs/FEATURE_TEST_TABLE.md)
- [3-Minute Demo Script](docs/DEMO_SCRIPT_3MIN.md)
- [6-Slide Pitch Deck](docs/PITCH_6_SLIDES.md)
- [30-Query Multilingual Evaluation Results](docs/eval_30_results.json)
