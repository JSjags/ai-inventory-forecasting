---
trigger: glob
globs: "db/**, **/*.sql"
description: "Rules for PostgreSQL schema changes and SQL."
---

# Database and migration rules

- Schema changes only through goose migrations in `db/migrations/NNNNN_name.sql` with `-- +goose Up` and `-- +goose Down`. Never edit an applied migration; add a new one.
- Keep the invariants: `stock_on_hand >= 0`; `UNIQUE (shop_id, client_ref)` on notes; unique product name per shop (case-insensitive); at most one `pending` and one `ordered` recommendation per product; transactions shape CHECK.
- Money `NUMERIC(14,2)`; quantities `NUMERIC(12,3)` in the base unit; timestamps `TIMESTAMPTZ`; dates for business days (shop timezone).
- Every tenant table has `shop_id` (directly or via a parent) and every query filters on it.
- Use expand-and-contract for anything that renames or drops a column that code still reads; add indexes with `CONCURRENTLY` on non-empty tables outside migrations that run in a transaction (goose `-- +goose NO TRANSACTION`).
- After any change: `make db-reset db-check`, update `docs/DATA_MODEL.md`, and if the change alters thesis Table 3.7 add a line to `docs/OPEN_QUESTIONS.md` section B.
- Seeds and demo data live in `db/seeds/`, never in migrations.
