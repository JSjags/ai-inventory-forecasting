# AI Inventory Forecasting: developer commands. `make help` lists everything.
SHELL := /bin/bash
COMPOSE := docker compose -f infra/docker-compose.yml --env-file .env
ML_DIR := services/ml
ML_VENV := $(ML_DIR)/.venv
ML_PY := $(CURDIR)/$(ML_VENV)/bin/python
ML_BIN := $(CURDIR)/$(ML_VENV)/bin

.DEFAULT_GOAL := help
.PHONY: help up down logs ps db-migrate db-reset db-check gen-sql api-run api-test api-lint \
        ml-install ml-run ml-test web-install web-dev web-test gen-api-types spec-validate spec-diff \
        check sync-workflows report fetch-data fetch-models e2e seed-demo smoke clean

help: ## list targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | column -t -s $$'\t'

# ---------- stack ----------
up: ## start db, api, ml, web (needs .env, see .env.example)
	@test -f .env || { echo "Missing .env: cp .env.example .env and set JWT_SECRET and INTERNAL_API_KEY"; exit 1; }
	$(COMPOSE) up --build -d
down: ## stop the stack
	$(COMPOSE) down
logs: ## follow logs
	$(COMPOSE) logs -f --tail=100
ps: ## container status
	$(COMPOSE) ps

# ---------- database (epic E01) ----------
db-migrate: ## apply goose migrations
	@echo "Not implemented yet: epic E01 (docs/tasks/E01-database.md)"; exit 1
db-reset: ## drop and re-apply migrations
	@echo "Not implemented yet: epic E01"; exit 1
db-check: ## stock-consistency invariant query must return zero rows
	@echo "Not implemented yet: epic E01"; exit 1
gen-sql: ## regenerate sqlc code
	@echo "Not implemented yet: epic E01"; exit 1

# ---------- go api ----------
api-run: ## run the Go API locally
	cd services/api && go run ./cmd/api
api-test: ## go vet + go test
	cd services/api && go vet ./... && go test ./...
api-lint: ## golangci-lint (install separately)
	cd services/api && golangci-lint run

# ---------- ml service ----------
ml-install: ## create Python 3.12 venv with uv and install the ML service with dev extras
	uv venv --python 3.12 --clear "$(ML_VENV)"
	uv pip install --link-mode=copy --python "$(ML_PY)" -e "$(ML_DIR)[dev]"
ml-run: ## run the ML service locally
	cd "$(ML_DIR)" && "$(ML_BIN)/uvicorn" app.main:app --reload --port 8000
ml-test: ## ruff + mypy + pytest
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	cd "$(ML_DIR)" && "$(ML_BIN)/ruff" check . && "$(ML_BIN)/mypy" app && "$(ML_BIN)/pytest"

# ---------- web ----------
web-install: ## npm install
	cd apps/web && npm install
web-dev: ## next dev
	cd apps/web && npm run dev
web-test: ## typecheck + lint + vitest
	@test -d apps/web/node_modules || $(MAKE) web-install
	cd apps/web && npm run typecheck && npm run lint && npm test
gen-api-types: ## TypeScript types from docs/api/openapi.api.yaml
	cd apps/web && npm run gen:api
e2e: ## Playwright against the running stack
	cd apps/web && npm run e2e

# ---------- specs and docs ----------
spec-validate: ## YAML, contracts, OpenAPI and Mermaid validation
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	PYTHON="$(ML_PY)" scripts/validate_specs.sh
spec-diff: ## FastAPI generated spec must equal docs/api/openapi.ml.yaml (epic E00-S4)
	@echo "Not implemented yet: epic E00 story 4"; exit 1
sync-workflows: ## regenerate .agents/workflows from .agents/skills
	python3 scripts/sync_workflows.py

check: api-test ml-test web-test spec-validate ## everything that must be green before you finish

# ---------- data, experiments, reports (epics E04-E14) ----------
fetch-data: ## download Favorita via Kaggle CLI (E04)
	@echo "Not implemented yet: epic E04"; exit 1
fetch-models: ## fetch released model folders into services/ml/models (E05/E07)
	@echo "Not implemented yet: epic E05/E07"; exit 1
report: ## rebuild all Chapter 4 tables and figures from saved CSVs (E14)
	@echo "Not implemented yet: epic E14"; exit 1
seed-demo: ## seed the demo shop for usability sessions (E12)
	@echo "Not implemented yet: epic E12"; exit 1
smoke: ## health, login, one note, dashboard (E12)
	@echo "Not implemented yet: epic E12"; exit 1

clean: ## remove build and cache folders
	rm -rf apps/web/.next apps/web/node_modules $(ML_VENV) services/api/bin
