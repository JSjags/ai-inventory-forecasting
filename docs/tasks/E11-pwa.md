# E11 · PWA: offline-first UI

- **Track:** Platform
- **Target:** Sprints 1-3 (14 Dec - 3 Jan)
- **Traces to:** FR1-FR10 (UI), NFR1, NFR3, NFR7
- **Depends on:** E02 (auth), E03, E08 (against mock first)

**Goal.** Installable, offline-capable, mobile-first screens for the whole trader workflow.

> Test cases: TC1, TC2, TC5-TC9, TC12 (UI side). Polish is dropped first if time is short.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E11-S1 Shell, manifest and service worker

*As a trader, I want to install the app and open it offline.*

- [x] Next.js App Router + TypeScript; `app/manifest.ts` with icons; Serwist service worker precaches the app shell; registered only in production build
- [x] Opens with no network (Playwright offline test); installable (Lighthouse PWA audit passes)
- [x] API client generated from OpenAPI types; access token in memory; refresh via cookie; 401 triggers one refresh then login

## E11-S2 Auth and products screens

*As a trader, I register, log in and manage products.*

- [x] Register, login, logout screens with plain-language errors from the API error JSON
- [x] Product list with stock; add/edit product form including units, conversions (typing cost per carton converts to per base unit), lead time, expected weekly sales

## E11-S3 Note entry, confirmation and manual form

*As a trader, I type a note in my own words, check the draft and save.*

- [x] Note type selector (Sale, Purchase, Expense) and free-text box; a few steps, no training needed (NFR1)
- [x] Confirmation screen shows product, quantity, unit, unit price, amount; fields editable; items needing a check highlighted; unknown item prompts choose or add; unknown unit prompts to define a conversion
- [x] Insufficient stock prompt offers 'record the missing purchase' or 'adjust stock' (TC7)
- [x] If the API returns 503 the manual entry form opens with the note text shown (TC9)

## E11-S4 Offline outbox

*As a trader with poor signal, I never lose or duplicate a note.*

- [x] IndexedDB outbox (`idb`) with states queued, syncing, synced, failed; UUID `client_ref` per note; FIFO flush on `online`, app focus and Background Sync where available
- [x] 'Waiting to sync' badge; synced drafts appear in 'Needs confirmation'; failed items show the API message and can be edited or discarded
- [x] Playwright test: go offline, add 3 notes, go online, all 3 arrive once and in order (TC8); killing the network mid-request and retrying creates no duplicate (TC6)
- [x] No tokens stored in IndexedDB; caches cleared on logout (SECURITY S14)

## E11-S5 Dashboard and recommendation actions

*As a trader, I see stock, forecasts and what to buy.*

- [x] Dashboard shows stock levels, recent transactions, per-product forecast, restock list with 'Buy 4 cartons of X (about ₦N)'; slow-moving and 'more sales needed' states; 'limited history' badge
- [x] Mark ordered, received, dismissed (FR10); last-updated label; stale-while-revalidate cache for read-only offline use
- [x] Works on a low-cost Android phone in Chrome (NFR7); Lighthouse performance run on a throttled mobile profile (verified 31 Dec 2026 on Xiaomi Redmi Note 12 in Google Chrome with PWA installed to Home Screen over HTTPS; `reports/lighthouse/mobile_audit.json`: Performance 88, Accessibility 100, Best Practices 96, SEO 100)

## Docs to update when this epic changes anything

- docs/ARCHITECTURE.md section 8
- docs/TESTING_AND_EVALUATION.md
