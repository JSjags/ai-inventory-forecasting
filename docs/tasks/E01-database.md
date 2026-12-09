# E01 · Database schema and migrations

- **Track:** Platform
- **Target:** Sprint 0 (9-13 Dec)
- **Traces to:** O1, NFR4, TR1, TR2
- **Depends on:** E00

**Goal.** The draft schema becomes versioned goose migrations with the invariants enforced and checkable.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E01-S1 Initial migrations

*As the developer, I want the schema applied by migrations, so that every environment has the same tables.*

- [ ] Turn `docs/schema/schema.draft.sql` into `db/migrations/00001_*.sql` (split into logical files if clearer), each with `-- +goose Up/Down`
- [ ] `make db-migrate` applies; `make db-reset` drops and re-applies; both idempotent
- [ ] Migration test in Go (testcontainers) applies Up then Down then Up
- [ ] Any change to the draft is recorded in DATA_MODEL.md and, if it alters Table 3.7, in OPEN_QUESTIONS B7

## E01-S2 Invariant checks

*As the researcher, I want a query proving stock equals history, so that ledger bugs are caught (thesis 3.4.8).*

- [ ] `make db-check` runs `db/checks/stock_consistency.sql` and prints zero rows on a healthy DB
- [ ] Integration test that applies random sales/purchases/adjustments then asserts zero rows
- [ ] Constraint tests: negative stock rejected, duplicate product name rejected, duplicate `client_ref` rejected, product-shape CHECK on expenses

## E01-S3 Typed queries

*As the developer, I want sqlc-generated Go code, so that SQL stays explicit but typed (ADR-011).*

- [ ] `services/api/sqlc.yaml` configured against `db/migrations`; `make gen-sql` regenerates `internal/platform/db/sqlc`
- [ ] pgx pool helper with a `WithTx(ctx, shopID, fn)` function used by every write path

## Docs to update when this epic changes anything

- docs/DATA_MODEL.md
- docs/OPEN_QUESTIONS.md B7 if the schema changed
