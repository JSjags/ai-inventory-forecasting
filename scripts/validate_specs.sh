#!/usr/bin/env bash
# Validate YAML (incl. Antigravity rule/skill/workflow frontmatter), contracts, OpenAPI and Mermaid diagrams.
# Needs node (npx) and Python with pyyaml. Mermaid needs Chrome: set PUPPETEER_EXECUTABLE_PATH if auto-detect fails.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
echo "== YAML parse + agent rule/skill/workflow frontmatter"; "$PY" scripts/check_yaml.py
echo "== Contracts (golden restock vectors, assumptions)"; "$PY" scripts/check_contracts.py
echo "== OpenAPI"; npx --yes @redocly/cli lint --config redocly.yaml docs/api/openapi.api.yaml docs/api/openapi.ml.yaml
echo "== Mermaid"; "$PY" scripts/check_mermaid.py
echo "All spec checks passed."
