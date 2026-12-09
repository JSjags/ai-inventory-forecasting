---
trigger: always_on
description: "Documentation must be updated in the same change as the code, including task checklists and contracts."
---

# Docs-update rule

Any change that alters behaviour, a contract, a schema, a command, a decision, or a number in the thesis must update the matching doc **in the same commit**:

| You changed | Update |
|---|---|
| HTTP request or response | `docs/api/openapi.api.yaml` or `openapi.ml.yaml` (and run `make spec-validate`) |
| Table, column, constraint | `db/migrations`, `docs/DATA_MODEL.md`, `docs/schema/schema.draft.sql` until it is retired |
| Flow, component, failure behaviour | `docs/ARCHITECTURE.md` diagram and text |
| Restock numbers or rounding | `docs/RESTOCK_LOGIC.md` and `contracts/restock_golden_cases.json` |
| ML data, models, seeds, metrics | `docs/ML_PLAN.md` |
| Stack-adjacent choice or deviation | new ADR in `docs/DECISIONS.md` |
| Question answered or discovered | `docs/OPEN_QUESTIONS.md` |
| Story finished | tick its boxes in `docs/tasks/E*.md` |
| Command, env var | `README.md`, `.env.example`, `Makefile` help |

Mermaid reminder: never put `;` in sequence-diagram message text. Keep docs concrete; delete stale statements instead of adding contradictions.
