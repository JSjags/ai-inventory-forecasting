---
name: add-endpoint
description: >-
  Adds or changes an HTTP endpoint on the Go API or the FastAPI ML service, contract first
  (OpenAPI), then handler, tests and docs. Use for any new route or any change to a request or
  response shape. Don't use for database-only changes (use add-migration) or UI-only work.
---

# Add or change an endpoint (contract first)

1. **Choose the service.** Public trader-facing routes live in the Go API (`docs/api/openapi.api.yaml`, path prefix `/api/v1`). Internal model routes (`/extract`, `/forecast`, `/health`) live in the ML service (`docs/api/openapi.ml.yaml`). The browser never calls the ML service.
2. **Check the thesis.** Is it in Table 3.8? If not, mark the operation `x-derived: true` and add a row in `docs/OPEN_QUESTIONS.md` section B. Never invent a route that duplicates an existing one.
3. **Edit the YAML first.** Add path, `operationId`, request and response schemas, and the error responses it can return (`400, 401, 404, 409, 422, 503` as relevant, all using the `Error` schema). Quote flow-mapping values that contain commas or colons. Run `make spec-validate`.
4. **Generate types**: `make gen-api-types` (web) and for the Go API implement against the spec. For the ML service, the Pydantic schemas must produce an OpenAPI that `make spec-diff` accepts.
5. **Write the failing tests** (handler/integration test with the success path, validation failure, auth failure 401, cross-shop 404 where relevant, and the thesis test case ID if one exists).
6. **Implement**: handler parses and validates, calls a service in `internal/<domain>`, errors map through `internal/httpx` to `{"error":{"code","message","details"}}`. Every query takes `shopID` from the token.
7. **Security check**: protected route behind auth middleware; ML routes require `X-Internal-Key`; no secrets or raw note text in logs.
8. `make check` green. Update `docs/ARCHITECTURE.md` if a flow changed, and the epic checklist.
9. Commit `E<epic>-S<n>: add <METHOD> <path>` including the YAML change in the same commit.
