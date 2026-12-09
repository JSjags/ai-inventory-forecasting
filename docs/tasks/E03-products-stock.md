# E03 · Products and stock ledger

- **Track:** Platform
- **Target:** Sprint 1 (14-20 Dec)
- **Traces to:** FR2, FR6, TR1, TR11
- **Depends on:** E01, E02

**Goal.** Products with units and conversions; stock changes only through ledger events; never negative.

> Test cases: TC3 (partial), TC7.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E03-S1 Product CRUD

*As a trader, I want to add and edit products, so that notes can be matched to them.*

- [ ] `GET/POST /products`, `PATCH /products/{id}` per OpenAPI; 409 on duplicate name (case-insensitive); archived products hidden
- [ ] Opening stock creates the starting `stock_on_hand` and `opening_stock`
- [ ] `unit_conversions` validated (positive numbers; purchase unit must be in conversions if set)
- [ ] `expected_weekly_sales` optional (cold start)

## E03-S2 Stock ledger core

*As the system, I must change stock only inside one DB transaction with the transaction rows (thesis 3.4.5).*

- [ ] `stock.Apply(ctx, tx, entries)` converts to base units, locks product rows `FOR UPDATE` in id order, inserts transactions, updates `stock_on_hand`
- [ ] A sale larger than stock returns a typed `ErrInsufficientStock` mapped to 422 with `details` listing product, requested, available (TC7)
- [ ] Concurrency test: two simultaneous sales cannot drive stock below zero
- [ ] Unit conversion test: purchase of 2 cartons adds 24 packs when 1 carton = 12 packs

## E03-S3 Stock adjustments and listing

*As a trader, I want to correct stock after a physical count, so that forecasts and advice use the truth.*

- [ ] `POST /stock-adjustments` records previous and counted quantity and sets stock; `GET /transactions` with `limit` and `before`
- [ ] `make db-check` still returns zero rows after adjustments

## Docs to update when this epic changes anything

- docs/DATA_MODEL.md invariants if changed
- docs/api/openapi.api.yaml
