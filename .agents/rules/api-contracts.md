---
trigger: glob
globs: "docs/api/**, contracts/**"
description: "Rules for editing OpenAPI specs and shared contracts."
---

# API contract rules

- `docs/api/openapi.api.yaml` (Go API) and `openapi.ml.yaml` (FastAPI) are the contracts. Public paths start `/api/v1`. Breaking changes need a new version path.
- Operations or fields not in thesis Table 3.8 carry `x-derived: true` and must be listed in `docs/OPEN_QUESTIONS.md` section B.
- Quote YAML flow-mapping values that contain commas or colons (`description: 'a, b'`), or the spec silently changes meaning.
- After edits run `make spec-validate` (Redocly lint, OpenAPI schema validation). Regenerate TypeScript types with `make gen-api-types`.
- `contracts/restock_golden_cases.json` changes only when the thesis formula or example changes; update both Go and Python tests in the same commit.
- `contracts/assumptions.yaml`: never change a `value`; set `status: confirmed` and add `confirmed_on` only on Jesse's say-so.
