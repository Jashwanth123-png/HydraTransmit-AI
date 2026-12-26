# System Architecture — HydraTransit AI

```mermaid
flowchart TB
    subgraph Client["Mobile-First Browser Client (React + Vite + Tailwind)"]
        UI["Planner & Picks UI"]
        Map["Leaflet + OpenStreetMap (Colour-coded Legs)"]
        Chat["Multilingual Chat (EN / TE / HI) + Voice (Web Speech)"]
        Tourist["Tourist Mode + Shareable QR Code"]
        Saved["Saved History, Checklists, Reminders & Feedback"]
        AdminUI["Password-Protected Admin Console"]
        Wake["Cold-Start Wake-Up Poller (/api/health)"]
    end

    subgraph Server["Single Render Free Web Service (FastAPI on $PORT)"]
        Static["Static SPA Mount (frontend/dist)"]
        Sec["Security Middleware (UUIDv4 Check, Regex Escape, Sliding Rate Limit, HMAC Admin Auth)"]
        API["REST API (/api/stops, /api/plan, /api/fare, /api/ticketing, /api/chat, /api/disruptions/simulate, /api/journeys, /api/admin/*)"]
        Router["Deterministic Graph & Dijkstra K-Paths + Mode-Slab Fare Engine + 4 Picks"]
        Agent["Gemini Tool-Calling Orchestrator (google-genai) + Deterministic Fallback NLP"]
        Trust["Trust Trace Recorder (Tools, Latency, MongoDB Collections & IDs)"]
    end

    subgraph Data["MongoDB Atlas (PyMongo AsyncMongoClient)"]
        TransitDB["Transit Network (cities, stops [2dsphere], routes, schedules, fares, transfers, ticketing_info)"]
        UserDB["Anonymous User Data (journeys, checklists, reminders, feedback)"]
    end

    Gemini["Google Gemini API (Function Calling Only)"]

    Client -->|"HTTPS"| Static
    Client -->|"/api/* + X-Anon-Id"| Sec
    Sec --> API
    API --> Router
    API --> Agent
    Agent -->|"Tool Calls Only"| Trust
    Trust --> Router
    Agent -->|"Function Declarations"| Gemini
    Router -->|"AsyncMongoClient"| TransitDB
    API -->|"AsyncMongoClient"| UserDB
```

## Key Architectural Guarantees
1. **Strict Separation of AI & Transit Computation**: Gemini never calculates fares or invents stop schedules; it invokes `find_routes`, `get_fare`, `get_stop_info`, and `get_ticketing` backed by MongoDB.
2. **Schema-Validated Storage**: All 11 MongoDB collections enforce `$jsonSchema` validation (`validationLevel: "strict"`), unique natural IDs, and a `2dsphere` index on `stops.location`.
3. **Resilient Degradation**: If `GEMINI_API_KEY` is missing or the Gemini API fails, the form planner works independently and chat falls back to the deterministic multilingual query parser.
