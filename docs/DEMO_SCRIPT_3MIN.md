# 3-Minute Competition Demo Script — HydraTransit AI

## 0:00 – 0:30 | Problem & Core Promise
- **Hook**: *"Commuters and visitors in Hyderabad struggle to combine Metro, TGSRTC buses, MMTS suburban rail, and walking transfers because schedules, fares, and ticketing rules live in separate silos—and generic AI chatbots hallucinate fake bus numbers and fares."*
- **Show**: Open the live app (`Planner & Map` tab), point out the **"Sample data - verify before travel"** banner and the **43-stop Hyderabad network** stored in MongoDB Atlas.

## 0:30 – 1:15 | Multi-Modal Planner, Picks, Comparison & Map
- **Action**: Click the **"Miyapur → Secunderabad"** quick trip (or type via autocomplete).
- **Point out**:
  1. **4 Recommended Picks with "Why"**: Fastest (37 mins, ₹35 via Red + Blue Metro), Cheapest (64 mins, ₹15 via Bus 194H + MMTS), Fewest Transfers, and Balanced.
  2. **Interactive Leaflet Map**: Colour-coded Metro Red/Blue lines, dashed walking link, and Origin/Ameerpet Interchange/Destination pins.
  3. **Constraint Fallback**: Uncheck Bus/MMTS/Walk on `HITEC City → Charminar` to show the **Alternative Route Notice** explaining *why* Metro-only is unavailable and offering the best fallback.

## 1:15 – 2:00 | Standout Feature 1 & 2: Disruption Simulator + Trust Panel
- **Action**: Click **Simulate Closure** in the **Live Disruption Simulator** and close **BLUE (METRO)**.
- **Point out**: Live re-planning instantly avoids Blue Line (`+8 mins, +₹5` detour via Red Line + Bus 10H), updates the map polylines, and prints a clear detour summary. Click **Restore All**.
- **Point out**: Expand the **Trust & Grounding Panel** showing exact MongoDB collections (`stops`, `routes`, `schedules`, `fares`, `transfers`) and document IDs backing every number.

## 2:00 – 2:40 | Multilingual AI Chat, Voice & Tourist QR Mode
- **Action**: Switch top-right language to **తెలుగు (Telugu)** or **हिंदी (Hindi)** -> open **AI Assistant** -> ask `"मियापुर से चारमीनार कैसे जाएं?"` (or follow up with `"सबसे सस्ता रास्ता कौन सा है?"`).
- **Point out**: Grounded tool call (`find_routes`), Trust audit trace, mic/listen voice controls, and **Open on Map** pre-selecting the exact discussed route.
- **Action**: On **Planner & Map**, click **Tourist QR** -> show high-contrast large instructions, landmark hints, **Read Aloud**, and scan-ready **QR Code** trip card.

## 2:40 – 3:00 | Persistence, Admin & Evaluation Wrap-Up
- **Action**: Briefly show **Saved & Checklist** (anonymous UUID persistence, zero login), **Ticketing**, and **Admin Portal** (password-protected CRUD + feedback moderation).
- **Close**: *"30-query multilingual evaluation achieved 96.7% accuracy (100% EN, 90% TE, 100% HI) with 30/30 zero-hallucination compliance. Thank you!"*
