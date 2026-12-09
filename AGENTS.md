# AGENTS.md: AI Inventory Forecasting (Jesse Abuaja's final year project)

You are helping build the **prototype for a BSc Computer Science final year project** at Miva Open University (supervisor: Dr. Atanda Oladayo Gbenga). The thesis is the specification. Code, docs and thesis must stay consistent.

**Project:** AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System for Small Retail Businesses. A trader types a sale, purchase or expense in English or Nigerian Pidgin, confirms the extracted fields, and gets daily demand forecasts and restock advice per product.

**Scope of "multilingual":** English, Nigerian Pidgin, and mixed notes only. Yoruba, Hausa, Igbo, voice, WhatsApp/Telegram are out of scope.

## Fixed decisions (never change; see `.agents/rules/fixed-stack.md`)

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router, TypeScript) as an **offline-first PWA** |
| Core API | **Go with Chi** (the only writer to the DB; owns restock formulas) |
| ML service | **FastAPI** (Python): `/extract`, `/forecast`, `/health`; internal only |
| Database | **PostgreSQL** |
| Restock | `ROP = DL + SS`, `SS = z × σe × √L`, order quantity in whole purchase units (Peak milk example: L=2, R=7, z=1.65, σe=2, 12 packs per carton → ROP 14, Q 43.9 packs → 4 cartons = ₦120,000) |
| Evaluation | MAE/RMSE vs seasonal naive; entity-level P/R/F1 (AfroXLMR vs Gemini); fill rate and stockout rate; SUS target **68** |

If a task seems to need a different technology, **stop**, write the question in `docs/OPEN_QUESTIONS.md`, and continue with something else.

## Read first, in this order

1. `docs/tasks/README.md` and the epic file you were given (stories and checklists).
2. `docs/ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/api/*.yaml` for the area you touch.
3. `docs/RESTOCK_LOGIC.md` before touching restock code. `docs/ML_PLAN.md` before touching ML.
4. `docs/OPEN_QUESTIONS.md` and `contracts/assumptions.yaml`: values marked *assumed* are used as written and must come from config, never hard-coded.

## Repo map

```
apps/web/           Next.js PWA            services/api/    Go + Chi core API
services/ml/        FastAPI + pipelines    db/migrations/   goose SQL migrations
infra/              docker-compose, Dockerfiles    contracts/   golden vectors, assumptions
docs/               specs, ADRs, tasks, API YAML   reports/     committed run records and CSV outputs
.agents/            Antigravity rules and skills   scripts/     validation and sync helpers
```

## Commands (run from repo root)

| Command | What it does |
|---|---|
| `make up` / `make down` | start / stop the Compose stack (db, api, ml, web) |
| `make check` | **everything**: lint + tests for all three codebases + spec validation. Must pass before you finish |
| `make api-test`, `make ml-test`, `make web-test` | one codebase |
| `make db-migrate`, `make db-reset`, `make db-check` | migrations; stock-consistency invariant query |
| `make spec-validate` | YAML, OpenAPI and Mermaid validation for `docs/` |
| `make report` | rebuild every Chapter 4 table and figure from saved CSVs |
| `make help` | list all targets |

## Conventions

- **One epic story at a time.** Commit message: `E08-S3: short imperative summary`. Small commits.
- **Contract first.** Change `docs/api/*.yaml` in the same commit as the code that implements it (skill `add-endpoint`).
- **Money:** `NUMERIC(14,2)` naira, integer kobo or decimal in Go, never float. **Quantities:** `NUMERIC(12,3)` in the product's base unit.
- **Errors from the Go API** always use `{"error":{"code","message","details"}}` with the status codes in thesis 3.4.11.
- **No real traders' notes, no secrets, no datasets, no model binaries in git.** `.env` is ignored.
- **Reproducibility:** ML work is scripts (`python -m pipelines.<x>`), seeded, and writes a JSON run record to `reports/runs/`. Notebooks only call scripts.
- **Test set is used once.** Only `pipelines.final_eval` touches the test period or test notes.
- **Mermaid:** no `;` inside sequence-diagram message text (it ends the statement). Run `make spec-validate` after editing diagrams.
- Prefer boring, small, tested code. No business logic belongs in handlers; handlers parse, call a service, map errors.
- One agent per service directory at a time.

## Definition of done (every story)

1. Every checkbox in the story is ticked in its `docs/tasks/E*.md` file, in the same commit.
2. `make check` is green.
3. New behaviour has tests; a bug fix has a regression test; requirement IDs (FR/NFR/TC) are named in test names or comments.
4. Docs listed under the epic's "Docs to update" are edited (rule `docs-update`).
5. No new TODO without an epic story or an entry in `docs/OPEN_QUESTIONS.md`.
6. Nothing in `contracts/assumptions.yaml` changed unless Jesse confirmed it (then set `status: confirmed` with a date).

## Skills (invoke with `/name` or let the agent pick)

`implement-feature` · `add-endpoint` · `add-migration` · `train-model` · `run-evaluation` · `sprint-kickoff` · `sprint-review` · `resolve-open-question`

## People and pace

Jesse is a senior full-stack engineer who values offline-first design. He reviews, runs the training notebooks and does the human steps (supervisor approval, annotators, trader sessions). Hard dates: **Chapter 4 due Mon 11 Jan 2027**, cycle ends **26 Mar 2027**. Timezone Africa/Lagos (UTC+1). The plan is tight: finish the MVP before polish (`docs/ROADMAP.md`).
