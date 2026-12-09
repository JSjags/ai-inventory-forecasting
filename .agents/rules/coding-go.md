---
trigger: glob
globs: "services/api/**"
description: "Coding standards for the Go + Chi core API."
---

# Go API standards (`services/api`)

- Go modules; layout `cmd/api` (main only) and `internal/<domain>` packages: `auth`, `products`, `notes`, `stock`, `restock`, `forecast`, `scheduler`, `dashboard`, `httpx`, `platform/{db,mlclient,config}`.
- Router: **Chi v5** on `net/http`. Handlers only parse and validate input, call a service function, and map errors through `httpx`. No SQL and no business rules in handlers.
- Every repository/query function takes `shopID` (from the JWT) as a required argument. Cross-shop access returns 404.
- Every write that touches stock goes through `stock.Apply` inside one DB transaction (`WithTx`); lock product rows `FOR UPDATE` in ascending id order.
- Data access: `pgx/v5` with `sqlc`-generated code; migrations with goose in `db/migrations`. No ORM.
- Money: integer kobo or `shopspring/decimal`; never `float64`. Quantities as decimals; floats only inside the restock calculation, rounded exactly as `docs/RESTOCK_LOGIC.md` says (`math.Ceil` with a `1e-9` epsilon guard for "round up").
- Errors: sentinel/typed errors in domain packages, mapped once in `httpx` to `{"error":{"code","message","details"}}` and the status codes of thesis 3.4.11. Never leak SQL or stack traces.
- Config from environment through `internal/platform/config`; assumed values (A4-A10) are config with the thesis value as default.
- Context everywhere; timeouts on every outbound call (ML: 5 s extract, 120 s forecast batch, one retry).
- Logging: `log/slog`, JSON, no secrets, no raw note text at info level.
- Tests: table-driven, `testing` + `testify` assertions; integration tests with `testcontainers-go` Postgres; name tests after requirement IDs (`TestTC7_InsufficientStock`). `go vet` and `golangci-lint` clean. Run `make api-test`.
- The Go seasonal naive forecast must match the Python one on the shared vectors in `contracts/`.
