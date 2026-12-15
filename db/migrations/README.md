# db/migrations

goose SQL migrations (`NNNNN_name.sql`, each with `-- +goose Up` and `-- +goose Down`). `00001_initial_schema.sql` implements the reference schema in `docs/schema/schema.draft.sql` (epic E01). Rules: `.agents/rules/database-migrations.md`; skill: `add-migration`.

Seeds for the demo shop go in `db/seeds/` (E12), never here. Invariant checks go in `db/checks/` (E01).
