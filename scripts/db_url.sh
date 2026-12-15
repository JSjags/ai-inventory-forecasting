#!/usr/bin/env bash
# Print DATABASE_URL from env or .env (stripping inline comments) with local Compose fallback.
set -euo pipefail
if [[ -n "${DATABASE_URL:-}" ]]; then
  printf '%s\n' "$DATABASE_URL"
  exit 0
fi
if [[ -f .env ]]; then
  val="$(grep -E '^DATABASE_URL=' .env | head -n1 | cut -d= -f2- | sed 's/[[:space:]]*#.*//;s/[[:space:]]*$//')"
  if [[ -n "$val" ]]; then
    printf '%s\n' "$val"
    exit 0
  fi
fi
printf '%s\n' 'postgres://fyp:fyp_dev_password@localhost:5432/fyp?sslmode=disable'
