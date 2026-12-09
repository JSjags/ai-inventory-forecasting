# services/api: Go + Chi core API

The only component that writes to PostgreSQL and the only caller of the ML service. Owns authentication, validation, the stock ledger, restock calculations and the nightly scheduler. Rules: `.agents/rules/coding-go.md`. Contract: `docs/api/openapi.api.yaml`.

```
cmd/api/              main (scaffold serves GET /healthz only)
internal/auth         E02    internal/products   E03    internal/stock      E03/E08
internal/notes        E08    internal/restock    E10    internal/forecast   E09
internal/scheduler    E09    internal/dashboard  E11    internal/httpx      error JSON, middleware
internal/platform/    config, db (pgx + sqlc), mlclient
```

```bash
make api-run      # go run ./cmd/api  (needs DATABASE_URL once E01 lands)
make api-test     # go vet + go test
```

Go 1.25 module `github.com/JSjags/ai-inventory-forecasting/services/api`. Dependencies are added by the epics (pgx, jwt, bcrypt via x/crypto, cron, sqlc, testcontainers).
