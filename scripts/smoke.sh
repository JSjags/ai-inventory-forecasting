#!/usr/bin/env bash
# Smoke test against a running stack (E12-S2): health -> login -> submit note -> dashboard -> restock list.
set -euo pipefail

API_URL="${API_URL:-http://localhost:8080}"
DEMO_EMAIL="${DEMO_EMAIL:-demo@mamangozi.test}"
DEMO_PASSWORD="${DEMO_PASSWORD:-DemoPassword123!}"

echo "1/5 Checking API /healthz at ${API_URL}..."
curl -fsS "${API_URL}/healthz" | grep -q '"ok"'
echo "ok   /healthz"

echo "2/5 Logging in as ${DEMO_EMAIL}..."
LOGIN_JSON="$(curl -fsS -X POST "${API_URL}/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"identifier\":\"${DEMO_EMAIL}\",\"password\":\"${DEMO_PASSWORD}\"}")"

TOKEN="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["access_token"])' "${LOGIN_JSON}")"
test -n "${TOKEN}"
echo "ok   /api/v1/auth/login"

echo "3/5 Submitting Pidgin smoke note..."
CLIENT_REF="smoke-$(date +%s)"
NOTE_STATUS="$(curl -sS -o /tmp/fyp_smoke_note.json -w '%{http_code}' -X POST "${API_URL}/api/v1/notes" \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${TOKEN}" \
  -d "{\"client_ref\":\"${CLIENT_REF}\",\"note_type\":\"sale\",\"text\":\"I don sell 2 pack Peak milk, 3,000 each\"}")"
if [ "${NOTE_STATUS}" = "200" ]; then
  echo "ok   /api/v1/notes returned 200 draft"
elif [ "${NOTE_STATUS}" = "503" ]; then
  echo "ok   /api/v1/notes returned 503 (expected when ML extractor model weights are not yet staged; manual fallback active)"
else
  echo "FAIL /api/v1/notes returned unexpected HTTP ${NOTE_STATUS}: $(cat /tmp/fyp_smoke_note.json)"
  exit 1
fi
rm -f /tmp/fyp_smoke_note.json

echo "4/5 Fetching /api/v1/dashboard..."
DASH_JSON="$(curl -fsS "${API_URL}/api/v1/dashboard" -H "Authorization: Bearer ${TOKEN}")"
python3 - "${DASH_JSON}" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
prods = d.get("products", [])
recs = d.get("restock_list", [])
fcs = d.get("forecasts", [])
assert len(prods) >= 8, f"expected >= 8 demo products, got {len(prods)}"
assert len(fcs) >= 1, f"expected >= 1 forecast series, got {len(fcs)}"
assert len(recs) >= 1, f"expected >= 1 restock recommendation, got {len(recs)}"
print(f"ok   /api/v1/dashboard ({len(prods)} products, {len(fcs)} forecasts, {len(recs)} restock recommendations)")
print(f"     sample advice: {recs[0]['message']}")
PY

echo "5/5 Checking /api/v1/products..."
curl -fsS "${API_URL}/api/v1/products" -H "Authorization: Bearer ${TOKEN}" | grep -q 'Peak milk'
echo "ok   /api/v1/products"
echo "ALL SMOKE CHECKS PASSED."
