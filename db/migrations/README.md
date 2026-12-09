# db/migrations

goose SQL migrations (`NNNNN_name.sql`, each with `-- +goose Up` and `-- +goose Down`). **Empty on purpose**: epic E01 turns the reference schema in `docs/schema/schema.draft.sql` into migrations. Rules: `.agents/rules/database-migrations.md`; skill: `add-migration`.

Seeds for the demo shop go in `db/seeds/` (E12), never here. Invariant checks go in `db/checks/` (E01).
