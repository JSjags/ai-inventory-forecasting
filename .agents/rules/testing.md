---
trigger: model_decision
description: "Apply when writing, changing or reviewing tests, or deciding what tests a change needs."
---

# Testing rules

- Pyramid: unit (Go `testing`, pytest, Vitest) → integration (Go with testcontainers Postgres) → contract (OpenAPI) → e2e (Playwright on Compose). See `docs/TESTING_AND_EVALUATION.md`.
- Every FR has at least one test with expected and actual result; name tests with the ID (`TestTC6_DuplicateClientRef`, `test_tc13_extract_requires_key`).
- The thesis cases TC1-TC14 are the acceptance suite. TC14 is the manual SUS session.
- Restock code must pass `contracts/restock_golden_cases.json` in both Go and Python.
- Invariant tests: stock never negative; stock equals opening + purchases − sales ± adjustments; one note one set of transactions per `client_ref`.
- Tests are deterministic: fixed seeds, no wall-clock dependence (inject a clock), no network, no real Gemini calls (use recorded fixtures).
- A bug fix starts with a failing regression test.
- Do not weaken or delete a failing test to get green; fix the code or raise it in `docs/OPEN_QUESTIONS.md`.
- Run `make check` before declaring done.
