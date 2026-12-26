# Feature-by-Feature Verification & Test Table

| # | Requirement / Feature | Implementation | Verification Evidence | Status |
|---|---|---|---|---|
| 1 | Source & destination input with autocomplete | `PlannerForm.tsx` + `GET /api/stops?q=` (escaped regex across EN/TE/HI/aliases) + nearby `2dsphere` lookup | `test_meta_stops_autocomplete_and_nearby`, browser verified | Passed |
| 2 | Bus, train (MMTS), metro & walking with mode filters | Seeded Metro (Red/Blue/Green), TGSRTC Bus, MMTS Rail, Walk transfers + mode toggles | `test_multimodal_alternatives_and_all_4_picks`, browser verified | Passed |
| 3 | Journey plans from available DB data | `TransitGraph.load_from_db` + state-space Dijkstra `plan_journey` | `test_routing.py`, browser verified | Passed |
| 4 | Simple step-by-step instructions | `LegSegment.instruction_en/te/hi` + `RouteSteps.tsx` expandable stops | `test_multimodal_alternatives_and_all_4_picks`, browser verified | Passed |
| 5 | Boarding, interchange & destination stops | Highlighted summary bar + origin/interchange/destination markers on map | `RouteSteps.tsx` + `TransitMap.tsx`, browser verified | Passed |
| 6 | Estimated time and cost | `compute_legs_fare` (continuous Metro slab, Pushpak flat, stage slabs, Smart Card -10%) + ride/wait/walk breakdown | `test_fares.py` (3 tests), browser verified | Passed |
| 7 | Comparison by time, cost & transfers | `ComparisonTable.tsx` sortable/clickable rows across options | `Planner & Map` browser verified (5 options compared) | Passed |
| 8 | Cheapest, Fastest, Fewest Transfers & Balanced picks with "why" | `select_curated_picks` generating EN/TE/HI reasons per pick | `PicksGrid.tsx` + `test_multimodal_alternatives_and_all_4_picks` | Passed |
| 9 | Natural-language chat with follow-up context | `POST /api/chat` + `ChatAssistant.tsx` session memory + `Open on Map` pre-selecting focused pick | `test_multilingual_chat_followup_and_edge_cases`, browser verified | Passed |
| 10 | Preferences (budget, modes, less walking, max transfers) | `PlannerPreferences` checked in routing & UI preferences panel | `test_strict_preference_unavailable_returns_fallback_with_reason`, `test_budget_constraint_fallback` | Passed |
| 11 | Alternative routes when preferred unavailable, with reason | Automatic constraint relaxation + localized `unavailable_reason` banner | `test_routing.py`, browser verified (`Metro`-only `HITEC -> Charminar` fallback) | Passed |
| 12 | Interactive map with colour-coded legs | Leaflet + OSM polylines (`#E11D48` Red, `#2563EB` Blue, `#16A34A` Green, `#EA580C` Bus, `#7C3AED` MMTS, dashed Walk) | `TransitMap.tsx`, desktop & mobile browser verified | Passed |
| 13 | Travel checklist and reminders | `checklists` & `reminders` collections + `/api/checklists`, `/api/reminders` + `SavedWorkspace.tsx` | `test_user_history_checklist_reminders_and_feedback_isolation`, browser verified | Passed |
| 14 | Ticket booking and travel procedures | `ticketing_info` collection (Metro QR/Smart Card, TGSRTC TIM/T24, MMTS UTS) + Ticketing tab | `test_plan_fare_ticketing_and_disruption_endpoints`, browser verified | Passed |
| 15 | English, Telugu & Hindi support | Full EN/TE/HI UI, stop aliases, instructions, ticketing, AI chat, voice locales (`en-IN`, `te-IN`, `hi-IN`) | `eval_30_queries.py` + Telugu & Hindi browser tests | Passed |
| 16 | Saved journey history (view, reopen, delete) | `journeys` collection keyed by UUIDv4 `X-Anon-Id` + Reopen & Delete actions | `test_user_history_checklist_reminders_and_feedback_isolation`, browser verified | Passed |
| 17 | Feedback on routes and information | `feedback` collection + `FeedbackModal.tsx` + Admin review workflow | `test_user_admin.py`, browser verified | Passed |
| S1 | Tool-calling agent (`find_routes`, `get_fare`, `get_stop_info`, `get_ticketing`) | `GroundedTransitTools` + Gemini `FunctionDeclaration` loop + deterministic fallback | `test_ai_agent.py` (including mocked Gemini SDK tool loop) | Passed |
| S2 | Trust panel showing tools called & DB records | `TrustPanel.tsx` + inline Chat Trust audit card (`record_ids`, `collections`, `latency_ms`) | `test_grounded_tools_and_trust_recorder`, browser verified | Passed |
| S3 | Disruption simulator (close line, re-plan live, explain) | `POST /api/disruptions/simulate` + `DisruptionSimulator.tsx` | `test_disruption_simulator_reroutes_around_closed_line`, browser verified (Blue Line closure) | Passed |
| S4 | Voice input & spoken directions with text fallback | `VoiceControls.tsx` (`SpeechRecognition` & `speechSynthesis`) with explicit text fallback notices | `VoiceMicButton` + `SpeakDirectionsButton` browser verified | Passed |
| S5 | Tourist mode with large simple text & QR trip card | `TouristModeModal.tsx` + `QRCodeSVG` + `?from=&to=&opt=&lang=` URL deep restoration | Browser verified Tourist QR modal & deep-link load | Passed |
| S6 | 30-query multilingual eval (real results only) | `backend/tests/eval_30_queries.py` (10 EN + 10 TE + 10 HI) | **29/30 (96.7%)** — EN 10/10 (100%), TE 9/10 (90%), HI 10/10 (100%), Zero Hallucination 30/30 | Passed |
| Q&S | Security, validation, rate limits, tests, schema/indexes | `AsyncMongoClient`, 12 `$jsonSchema` collections (incl. `users`), `2dsphere`, rate limiters, scrypt user auth, HMAC `ADMIN_PASSWORD`, regex escape | `pytest` full suite + `npm run build` | Passed |
| UI+ | Attractive Landing Page & User Login / Sign Up | `LandingPage.tsx` (EN/TE/HI hero, metrics, preview card, guest & auth CTAs) + `AuthPage.tsx` (`/api/auth/register`, `/api/auth/login`, `/api/auth/me`) | `test_user_auth.py` + desktop & mobile browser verified | Passed |
