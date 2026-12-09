# E08 · Notes API and confirmation

- **Track:** Platform
- **Target:** Sprints 1-2 (14-27 Dec)
- **Traces to:** FR3, FR4, FR5, FR6, TR2, TR4, TR11
- **Depends on:** E02, E03 (mock ML first; real after E07)

**Goal.** A note becomes a draft, the trader confirms it, and stock changes exactly once.

> Test cases: TC1-TC7, TC9.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E08-S1 ML client

*As the Go API, I want a resilient client for the ML service.*

- [ ] `internal/platform/mlclient`: base URL and key from env, `/extract` 5 s timeout (A10), one retry after a short wait, typed errors
- [ ] A fake ML server (`httptest`) used in tests, plus `ML_MODE=mock` for the Compose stack so the web team never waits for the model

## E08-S2 Submit a note

*As a trader, I want to type a note and see a draft.*

- [ ] `POST /notes` validates body (non-empty, max 1,000 chars, valid type), saves `pending`, calls `/extract`, returns draft (TC1, TC5)
- [ ] Idempotent on `client_ref`: repeat returns original result and creates no second note (TC6)
- [ ] ML failure after retry returns 503 with the note left `pending` (TC9)

## E08-S3 Span conversion and matching

*As the system, I turn spans into numbers, units and a product.*

- [ ] `internal/notes/parse`: '2.5k' to 2500, 'half' to 0.5, 'two thousand five hundred' to 2500, 'N10,000'/'₦10k'/'10k naira' to amount; table-driven tests with Pidgin and English examples
- [ ] Unit mapping to a standard list; missing total or unit price derived from other fields; missing price filled from `selling_price` and marked `needs_check` (TC4)
- [ ] Fuzzy match on name and aliases returns best product above a threshold or none (TC3); threshold in config

## E08-S4 Confirm

*As a trader, I confirm the draft and my stock updates.*

- [ ] `POST /notes/{id}/confirm` writes transactions + stock in one DB transaction through `stock.Apply` (E03); note becomes `confirmed`
- [ ] Cannot confirm without product, quantity and unit (TC4); only corrected entries are saved (TC2)
- [ ] Insufficient stock returns 422 with the details the PWA needs to offer a purchase or adjustment (TC7)
- [ ] After commit, evaluate stock position against the stored reorder point and create a recommendation immediately if at or below (E10 hook)

## Docs to update when this epic changes anything

- docs/api/openapi.api.yaml
- docs/ARCHITECTURE.md section 5 if flow changed
