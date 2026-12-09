---
name: add-migration
description: >-
  Creates a goose SQL migration for PostgreSQL, keeps invariants, and updates the data model
  docs. Use for any table, column, index or constraint change, or for turning the draft schema
  into migrations. Don't use for seed or demo data (put that in db/seeds) or for query-only
  changes.
---

# Add a database migration

1. **Read** `docs/DATA_MODEL.md` (invariants section) and the rule `database-migrations`. Confirm the change is needed by a story; if it alters thesis Table 3.7, add a line to `docs/OPEN_QUESTIONS.md` section B7.
2. **Create** `db/migrations/NNNNN_short_name.sql` (next number) with `-- +goose Up` and `-- +goose Down`. One logical change per file. Never edit an applied migration.
3. **Keep the invariants**: `stock_on_hand >= 0`; unique `(shop_id, client_ref)`; unique product name per shop (case-insensitive); one `pending` and one `ordered` recommendation per product; transaction shape CHECK; `shop_id` on tenant tables.
4. **Types**: money `NUMERIC(14,2)`, quantities `NUMERIC(12,3)` base unit, `TIMESTAMPTZ`, dates for business days.
5. **Large or risky changes** use expand and contract; index creation on existing data uses `CONCURRENTLY` with `-- +goose NO TRANSACTION`.
6. **Verify**: `make db-reset` (applies Up), then `make db-check` (stock consistency returns zero rows), then run the migration test (Up, Down, Up). Update sqlc queries and run `make gen-sql`.
7. **Docs**: edit `docs/DATA_MODEL.md` (ERD, table notes, invariants) and, while it exists, `docs/schema/schema.draft.sql`.
8. `make check`. Commit `E01-S1: add <what>`.
