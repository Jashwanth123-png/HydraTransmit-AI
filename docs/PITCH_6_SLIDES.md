# 6-Slide Competition Pitch Deck — HydraTransit AI

---

## Slide 1: Title & Hook
**HydraTransit AI — Zero-Hallucination Multi-Modal Journey Assistant**
- *Tagline*: One unified, multilingual companion for Hyderabad Metro, TGSRTC Bus, MMTS Rail & Walking.
- *Core Differentiator*: **Deterministic routing + MongoDB ground truth** paired with **Gemini tool-calling explanations & translation**.

---

## Slide 2: The Problem
- **Fragmented Urban Transit**: Commuters & tourists juggle separate apps for Metro QR, TGSRTC buses, MMTS rail, and station walks.
- **Hidden Trade-offs**: Fastest (Metro) vs. 3x Cheaper (MMTS + Bus) vs. Direct (0 transfers) is hard to compare.
- **Language & Trust Gap**: Visitors need Telugu, Hindi, and English guidance, while standard LLMs invent non-existent routes and fares.

---

## Slide 3: Our Solution & Architecture
- **100% Grounded Engine**:
  - **MongoDB Atlas (`AsyncMongoClient`)**: 11 schema-validated collections, unique keys, `2dsphere` geospatial stop search, and GTFS import support.
  - **State-Space Dijkstra + k-Paths**: Computes genuine multi-modal alternatives & exact slab fares (e.g., continuous Metro paid-area pricing).
  - **Gemini Function Calling**: Only invokes `find_routes`, `get_fare`, `get_stop_info`, and `get_ticketing`—with deterministic NLP fallback if AI fails.

---

## Slide 4: Standout Features Built for Real Commuters
1. **Trust & Grounding Panel**: Inspect every tool call, latency, and exact MongoDB document ID behind the answer.
2. **Live Disruption Simulator**: Close any Metro/Bus/MMTS line and see instant detour re-routing + time/cost deltas.
3. **Tourist Mode + QR Trip Card**: Large high-contrast instructions, landmarks, voice read-aloud, and scannable QR deep-link sharing.
4. **EN / TE / HI + Voice**: Seamless English, Telugu, and Hindi UI, instructions, chat, and Web Speech input/output with text fallback.

---

## Slide 5: Verification & Real Benchmark Results
- **Automated Test Coverage**: Unit & integration suites covering MongoDB `$jsonSchema`, `2dsphere`, routing, continuous vs. multi-leg fares, security, rate limits, and admin CRUD.
- **30-Query Multilingual Evaluation** (10 EN + 10 TE + 10 HI):
  - **Overall Accuracy**: **96.7% (29/30)**
  - **English**: **100.0% (10/10)** | **Telugu**: **90.0% (9/10)** | **Hindi**: **100.0% (10/10)**
  - **Zero Hallucination**: **30/30 (100%)** — every cited INR fare matched deterministic tool output.

---

## Slide 6: Deployment & What's Next
- **Production-Ready Single Render Service**: Dockerized FastAPI serving `/api/*` and React `dist/`, cold-start wake-up UX, password-protected Admin console, and anonymous UUID trip history.
- **Next Steps**:
  1. Ingest live TGSRTC/HMRL **GTFS & GTFS-Realtime** feeds via our built-in `gtfs_importer.py` pipeline.
  2. Expand across additional Indian metro cities using our multi-city `city_id` MongoDB schema.
