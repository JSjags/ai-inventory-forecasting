---
trigger: glob
globs: "apps/web/**"
description: "Coding standards for the Next.js offline-first PWA."
---

# Web (Next.js PWA) standards (`apps/web`)

- Next.js App Router, React, TypeScript `strict`. Mobile-first design for low-cost Android phones in Chrome; desktop must also work (NFR7). Plain, short wording; the UI is English.
- **Offline-first:** the app shell is precached by the Serwist service worker; notes go through an IndexedDB outbox (`idb`) with a UUID `client_ref`; flush FIFO on `online`, app focus, and Background Sync where available. Never delete an outbox row before a 200 response. See `docs/ARCHITECTURE.md` section 8.
- Never store tokens in IndexedDB or localStorage: access token in memory, refresh token only in the HTTP-only cookie. Clear caches on logout. Do not runtime-cache authenticated API responses except the dashboard and product list.
- API types are generated from `docs/api/openapi.api.yaml` (`make gen-api-types`); do not hand-write response types. Server state with TanStack Query; validate untrusted input with zod.
- The PWA calls only the Go API. Never call the ML service or any LLM from the browser.
- Show API error messages as returned (`error.message`); handle 401 with one silent refresh, then login.
- Money formatting: `Intl.NumberFormat('en-NG', {style:'currency', currency:'NGN'})`. Never do restock math in the browser; show server-built messages.
- Accessibility basics: labels on inputs, 44 px touch targets, sufficient contrast, no information by colour alone.
- Tests: Vitest for logic (outbox, parsing of API errors), Playwright for flows with mobile viewport and offline emulation (TC1, TC2, TC8, TC9). `tsc`, `eslint` clean. Run `make web-test`.
- Next.js 16 runs Turbopack by default; use Serwist's Turbopack integration (verify against current Serwist and Next.js docs when wiring it, then record the exact setup in `docs/DECISIONS.md` ADR-001).
