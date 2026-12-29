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
        check sync-workflows report fetch-data fetch-models e2e seed-demo smoke tunnel clean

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
db-migrate: ## apply goose migrations (idempotent)
	@DB_URL="$$(bash scripts/db_url.sh)"; goose -dir db/migrations postgres "$$DB_URL" up
db-reset: ## drop and re-apply all goose migrations (idempotent)
	@DB_URL="$$(bash scripts/db_url.sh)"; goose -dir db/migrations postgres "$$DB_URL" reset && goose -dir db/migrations postgres "$$DB_URL" up
db-check: ## stock-consistency invariant query must return zero rows
	@DB_URL="$$(bash scripts/db_url.sh)"; \
	if command -v psql >/dev/null 2>&1; then \
		OUT="$$(psql "$$DB_URL" -v ON_ERROR_STOP=1 -At -f db/checks/stock_consistency.sql)"; \
	else \
		OUT="$$($(COMPOSE) exec -T db psql -U "$${POSTGRES_USER:-fyp}" -d "$${POSTGRES_DB:-fyp}" -v ON_ERROR_STOP=1 -At < db/checks/stock_consistency.sql)"; \
	fi; \
	if [ -n "$$OUT" ]; then \
		echo "FAIL: stock consistency drift detected:"; \
		echo "$$OUT"; \
		exit 1; \
	fi; \
	echo "ok   db/checks/stock_consistency.sql returned 0 rows"
gen-sql: ## regenerate sqlc typed Go queries (ADR-011)
	cd services/api && sqlc generate

# ---------- go api ----------
api-run: ## run the Go API locally
	cd services/api && go run ./cmd/api
api-test: ## go vet + go test (auto-detects Colima socket for testcontainers)
	@DOCKER_HOST_VAL="$${DOCKER_HOST:-}"; \
	if [ -z "$$DOCKER_HOST_VAL" ] && [ -S "$$HOME/.colima/default/docker.sock" ]; then \
		DOCKER_HOST_VAL="unix://$$HOME/.colima/default/docker.sock"; \
	fi; \
	RYUK_OFF="$${TESTCONTAINERS_RYUK_DISABLED:-true}"; \
	cd services/api && DOCKER_HOST="$$DOCKER_HOST_VAL" TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock TESTCONTAINERS_RYUK_DISABLED="$$RYUK_OFF" go vet ./... && DOCKER_HOST="$$DOCKER_HOST_VAL" TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock TESTCONTAINERS_RYUK_DISABLED="$$RYUK_OFF" go test -v ./...
api-lint: ## golangci-lint (install separately)
	cd services/api && golangci-lint run

# ---------- ml service ----------
ml-install: ## sync Python 3.12 venv from uv.lock with dev extras (ADR-013)
	cd "$(ML_DIR)" && UV_LINK_MODE=copy uv sync --frozen --extra dev --python 3.12
ml-run: ## run the ML service locally
	cd "$(ML_DIR)" && "$(ML_BIN)/uvicorn" app.main:app --reload --port 8000
ml-test: ## ruff + mypy + pytest
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	cd "$(ML_DIR)" && "$(ML_BIN)/ruff" check . && "$(ML_BIN)/mypy" app && "$(ML_BIN)/pytest"

# ---------- web ----------
web-install: ## npm ci (uses committed package-lock.json)
	cd apps/web && npm ci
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
spec-diff: ## FastAPI generated spec must match docs/api/openapi.ml.yaml (E00-S4)
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	"$(ML_PY)" scripts/spec_diff.py
sync-workflows: ## regenerate .agents/workflows from .agents/skills
	python3 scripts/sync_workflows.py

check: api-test ml-test web-test spec-validate spec-diff ## everything that must be green before you finish

# ---------- data, experiments, reports (epics E04-E14) ----------
fetch-data: ## download Favorita via Kaggle CLI into services/ml/data/raw (E04, needs D2 creds)
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	cd "$(ML_DIR)" && "$(ML_PY)" -m pipelines.forecasting.fetch_data
fetch-models: ## fetch released model folders into services/ml/models (E05/E07)
	@echo "Not implemented yet: epic E05/E07"; exit 1
report: ## rebuild all Chapter 4 tables and figures from saved CSVs (E14)
	@test -x "$(ML_PY)" || $(MAKE) ml-install
	cd "$(ML_DIR)" && "$(ML_PY)" -m pipelines.report --reports-dir "$(CURDIR)/reports" --out-dir "$(CURDIR)/reports/out"
seed-demo: ## seed the demo shop for usability sessions (E12-S2)
	@DB_URL="$$(bash scripts/db_url.sh)"; \
	cd services/api && DATABASE_URL="$$DB_URL" ML_MODE="$${ML_MODE:-mock}" go run ./cmd/seed-demo
smoke: ## health, login, one note, dashboard and restock list (E12-S2)
	bash scripts/smoke.sh
tunnel: ## expose local stack over free HTTPS + mobile QR code (E12-S3 Tier-0 fallback)
	ssh -4 -o ServerAliveInterval=15 -R 80:localhost:3000 nokey@localhost.run

clean: ## remove build and cache folders
	rm -rf apps/web/.next apps/web/node_modules $(ML_VENV) services/api/bin
