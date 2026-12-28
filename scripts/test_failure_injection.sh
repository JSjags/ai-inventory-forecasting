#!/usr/bin/env bash
# Failure injection script (E12-S1, TC9 & TC10):
# Stops the live `ml` container, verifies:
#   - TC9: POST /api/v1/notes returns 503 with note_id left pending (app does not crash)
#   - TC10: POST /internal/jobs/nightly?sync=true succeeds via Go seasonal-naive fallback & dashboard stays populated
# Then restarts `ml` back to healthy.
set -euo pipefail

COMPOSE="docker compose -f infra/docker-compose.yml --env-file .env"
API_URL="${API_URL:-http://localhost:8080}"
DEMO_EMAIL="${DEMO_EMAIL:-demo@mamangozi.test}"
DEMO_PASSWORD="${DEMO_PASSWORD:-DemoPassword123!}"
INTERNAL_KEY="$(grep -E '^INTERNAL_API_KEY=' .env | head -n1 | cut -d'=' -f2-)"

cleanup() {
  echo "Restarting ml container..."
  ${COMPOSE} start ml >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "1/4 Stopping ml container to inject failure..."
${COMPOSE} stop ml

echo "2/4 Logging in as demo trader..."
LOGIN_JSON="$(curl -fsS -X POST "${API_URL}/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"identifier\":\"${DEMO_EMAIL}\",\"password\":\"${DEMO_PASSWORD}\"}")"
TOKEN="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["access_token"])' "${LOGIN_JSON}")"

echo "3/4 TC9: Submitting note while ml is stopped (expect HTTP 503 with pending note_id)..."
CODE="$(curl -sS -o /tmp/fyp_fi_tc9.json -w '%{http_code}' -X POST "${API_URL}/api/v1/notes" \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${TOKEN}" \
  -d "{\"client_ref\":\"fi-tc9-$(date +%s)\",\"note_type\":\"sale\",\"text\":\"I don sell 1 pack Peak milk 3000\"}")"
if [ "${CODE}" != "503" ]; then
  echo "FAIL TC9: expected 503 while ml stopped, got ${CODE}: $(cat /tmp/fyp_fi_tc9.json)"
  exit 1
fi
python3 -c 'import json; d=json.load(open("/tmp/fyp_fi_tc9.json")); assert d["error"]["code"]=="ml_unavailable" and d["error"]["details"]["note_id"]>0'
rm -f /tmp/fyp_fi_tc9.json
echo "ok   TC9 passed (503 ml_unavailable with pending note_id)"

echo "4/4 TC10: Running nightly forecast job while ml is stopped (expect 202 via Go seasonal-naive fallback)..."
NIGHTLY_CODE="$(curl -sS -o /tmp/fyp_fi_tc10.json -w '%{http_code}' -X POST "${API_URL}/internal/jobs/nightly?sync=true" \
  -H "X-Internal-Key: ${INTERNAL_KEY}")"
if [ "${NIGHTLY_CODE}" != "202" ]; then
  echo "FAIL TC10: expected 202, got ${NIGHTLY_CODE}: $(cat /tmp/fyp_fi_tc10.json)"
  exit 1
fi
rm -f /tmp/fyp_fi_tc10.json

DASH_JSON="$(curl -fsS "${API_URL}/api/v1/dashboard" -H "Authorization: Bearer ${TOKEN}")"
python3 - "${DASH_JSON}" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
assert len(d.get("forecasts", [])) >= 1, "dashboard forecasts empty after TC10 fallback"
assert len(d.get("restock_list", [])) >= 1, "dashboard restock_list empty after TC10 fallback"
print(f"ok   TC10 passed (dashboard still shows {len(d['forecasts'])} forecasts and {len(d['restock_list'])} restock items)")
PY

echo "Restarting ml container and waiting for healthy..."
${COMPOSE} up -d ml --wait
echo "ALL FAILURE INJECTION CHECKS (TC9 & TC10) PASSED."
