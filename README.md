# AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System

BSc Computer Science final year project, Miva Open University. Student: Jesse Abuaja. Supervisor: Dr. Atanda Oladayo Gbenga.

A small-shop trader types a sale, purchase or expense in English or Nigerian Pidgin (for example "I sell 3 peak milk for 2500 each"). The system extracts the product, quantity, price and note type, shows them for confirmation, updates stock, forecasts daily demand per product, and recommends what to restock and how many cartons to buy.

This repository is a **planning package plus empty scaffold**. It holds the specification, architecture, API contracts, backlog and agent instructions. Feature code has not been written yet. Google Antigravity agents are meant to build it, epic by epic.

## Status (15 Dec 2026)

| Area | State |
|---|---|
| Docs, ADRs, OpenAPI, draft SQL schema, epics | Re-baselined 15 Dec 2026 (`docs/sprints/2026-12-15-kickoff.md`). Mermaid, YAML and OpenAPI checks pass. |
| Go API | Chi skeleton + DB layer (E01): `/healthz`, `-healthcheck` probe, goose migrations (`db/migrations/00001_initial_schema.sql`), stock-consistency check (`make db-check`), `sqlc` typed queries (`make gen-sql`), `pgx/v5` pool + `WithTx`. `go vet`, `go test` (testcontainers Postgres 17), and `golangci-lint` pass |
| ML service | FastAPI skeleton: `/health`; `/extract` and `/forecast` validate request schemas + `X-Internal-Key` then return 501. 6 tests, ruff, mypy, and `make spec-diff` pass (`uv` Python 3.12 venv) |
| Web | Next.js 16 PWA shell with manifest. `typecheck`, `lint`, `test`, `build` pass |
| Docker images and `infra/docker-compose.yml` | **Verified healthy (E00-S1).** `make up` boots `db`, `ml`, `api`, and `web` healthy; `ml` is isolated on the internal `backend` network (host `curl :8000` fails; `web` cannot resolve `ml`). |
| Makefile | Verified (`make up`, `make ps`, `make check`, path-space safe, `uv` Python 3.12). |
| CI, git remote | `.github/workflows/ci.yml` added with path-filtered `api`, `ml`, `web`, and `contracts` jobs (E00-S3); awaiting GitHub remote (`OPEN_QUESTIONS E3`) to run Actions and enable branch protection. |

## Run it

Prerequisites: Docker with Compose v2, GNU make. For local work without Docker: Go 1.25, Python 3.12+, Node 22+.

```bash
cp .env.example .env
# set JWT_SECRET and INTERNAL_API_KEY:  openssl rand -base64 48
make up            # db (postgres:17), ml, api, web
make ps
curl localhost:8080/healthz      # Go API
open http://localhost:3000       # web (the ML service is internal and not published)
make down
```

Without Docker, per service: `make api-run`, `make ml-install && make ml-run`, `make web-install && make web-dev`. Run `make check` before you finish any task (Go, ML and web tests, then spec validation), and install local secret/format hooks with `pre-commit install` (`.pre-commit-config.yaml` runs `gitleaks`, `ruff`, `gofmt`, and YAML/file checks). `make help` lists every target. Targets that belong to later epics print which epic implements them.

## How the system fits together

```mermaid
flowchart LR
  T[Trader on phone] --> W[Next.js PWA with IndexedDB outbox]
  W -->|HTTPS JSON| A[Go + Chi API]
  A --> P[(PostgreSQL)]
  A -->|X-Internal-Key| M[FastAPI ML service]
  M --- X[AfroXLMR extractor]
  M --- F[Forecast models]
```

The Go API is the only component that writes to the database and the only caller of the ML service. Restock maths lives in Go. Details and nine more diagrams: `docs/ARCHITECTURE.md`.

## Start here

1. `docs/PRD.md`: requirements traced back to the thesis.
2. `docs/ROADMAP.md`: sprints and milestones to Chapter 4 on 11 Jan 2027.
3. `docs/tasks/README.md`: epic index E00 to E15 and the lanes that can run in parallel.
4. `docs/OPEN_QUESTIONS.md`: section A lists Chapter 3 values that were assumed and must be confirmed by Jesse. Section B lists gaps and inconsistencies in the thesis.

## Repo map

```
AGENTS.md                  always-on instructions for Antigravity (and any other agent)
.agents/rules/             12 rules (always_on, glob and model_decision)
.agents/skills/            8 skills (canonical task playbooks)
.agents/workflows/         generated legacy /commands (do not edit; make sync-workflows)
apps/web/                  Next.js PWA
services/api/              Go + Chi core API (internal/<domain> packages are empty doc.go stubs)
services/ml/               FastAPI service + offline pipelines (forecasting, extraction, notes, simulation, usability)
db/migrations/             goose migrations (empty; E01). db/seeds, db/checks
infra/docker-compose.yml   db, api, ml, web
contracts/                 restock golden vectors, assumptions.yaml
docs/                      PRD, ARCHITECTURE, DATA_MODEL, RESTOCK_LOGIC, ML_PLAN, MULTILINGUAL,
                           TESTING_AND_EVALUATION, SECURITY, DEPLOYMENT, ROADMAP, DECISIONS (ADR-001..016),
                           OPEN_QUESTIONS, THESIS_MAPPING, api/*.yaml, schema/schema.draft.sql, tasks/E00..E15
reports/                   committed experiment run records and CSV outputs
scripts/                   validate_specs.sh, check_yaml.py, check_contracts.py, check_mermaid.py, sync_workflows.py
```

## Using this in Google Antigravity

Open the repository root as the workspace folder (File, Open Folder). Antigravity reads `AGENTS.md` automatically and loads the rules in `.agents/rules/`. Suggested first prompts:

1. "Read AGENTS.md and docs/tasks/README.md, then do epic E00 story 1: get `make up` working and fix whatever breaks."
2. "Run the `sprint-kickoff` skill for Sprint 0."
3. Then one epic per agent. The lanes in `docs/tasks/README.md` show which epics do not touch the same files.

### What was verified about Antigravity (docs checked 9 Dec 2026)

Antigravity changes quickly, so re-check if something stops loading. This is what the documentation said on the day this was written. I did not run Antigravity itself, so rule loading is not tested end to end.

- `.agents/` is the current default folder. `.agent/` is the older name and is still recognised. This repo uses `.agents/`.
- `AGENTS.md` (and `GEMINI.md`) at the root need no frontmatter and are always on.
- Rules are flat `.agents/rules/*.md` files. Subfolders are ignored unless registered in `.agents/rules.json`, and rules are not loaded from folders below the workspace folder. This is why per-service rules here use `glob` triggers instead of living in `services/*/`.
- Rule frontmatter needs `trigger` set to `always_on`, `model_decision`, `glob` or `manual`. `model_decision` requires `description`. `glob` requires `globs`. A rule with missing or invalid frontmatter is silently discarded. `scripts/check_yaml.py` checks all of this.
- Limits: 24,000 bytes per rule file, and about 20k tokens in total for rules. Keep rules short and put detail in `docs/`.
- **Workflows are deprecated in favour of skills.** Legacy `.agents/workflows/*.md` still work as `/name` commands, limited to 12,000 characters. A skill is `.agents/skills/<name>/SKILL.md` with `name` and `description` frontmatter (description at most 1,024 characters, body under 500 lines).
- Design choice (ADR-015): skills are the source of truth, and `scripts/sync_workflows.py` generates the legacy workflow files so `/commands` also work. This differs from the literal `.agent/rules` plus `.agent/workflows` layout that was first requested, because of the deprecation.

## Rules of the project

- The thesis is the specification. Anything not in it is tagged derived and listed in `docs/OPEN_QUESTIONS.md` section B.
- Values the thesis states but that were assumed while drafting Chapter 3 (note split 200/200/100, Jaccard 0.8, bcrypt cost 12, token lifetimes, lockout, seeds, timeouts, the second annotator, the Peak milk figures and the stockout rule) live in `contracts/assumptions.yaml` with `status: assumed`. They are never changed silently.
- No real traders' data, no secrets, no model weights in git (ADR-014). Participant data uses codes only.

## Known gaps

- No GitHub remote yet (`.github/workflows/ci.yml` is in place; once `JSjags/ai-inventory-forecasting` is created and pushed, enable branch protection on `main` requiring the `api`, `ml`, `web`, and `contracts` CI checks to pass before merge). Hosting choice is open (`docs/DEPLOYMENT.md`): the ML service does not fit Render's free 512 MB tier.
- Hosting and library facts in the docs were true on 9 Dec 2026 and should be re-checked before deployment.
- The timeline is tight: Sprints 1 and 2 of the Chapter 3 plan had already passed before coding began. `docs/ROADMAP.md` is re-baselined from 15 Dec 2026 and defines fallbacks (gates G1 to G5).
