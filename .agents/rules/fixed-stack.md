---
trigger: always_on
description: "Hard constraint: the technology stack and core formulas are fixed by the thesis and must never be changed."
---

# Never change the fixed stack

The stack is fixed by the approved thesis (Chapter 3, Sections 3.4.5 and 3.8). Do not replace, add an alternative to, or bypass any of these:

- Frontend: **Next.js PWA** (offline-first, service worker, IndexedDB outbox).
- Core API: **Go with the Chi router**. Not Gin, Echo, Fiber or the stdlib mux alone.
- ML and extraction: **FastAPI** (Python). Models are Prophet, LightGBM, AfroXLMR-base (+ Gemini Flash only for the extraction experiment).
- Database: **PostgreSQL**. No other datastore, no ORM that hides transactions.
- Restock formulas: `ROP = DL + SS`, `SS = z × σe × √L`, `Q = forecast(L+R) + z × σe × √(L+R) − I`, rounded **up** to purchase units. See `docs/RESTOCK_LOGIC.md`.
- Only the Go API writes to the database and calls the ML service. The ML service stores nothing and is internal.
- No external LLM in the deployed system (NFR5).

Adding a library inside a chosen technology is fine if it is free and open source and recorded in `docs/DECISIONS.md` when it is significant. Anything else needs Jesse's decision: write it in `docs/OPEN_QUESTIONS.md` and move on to another task.
