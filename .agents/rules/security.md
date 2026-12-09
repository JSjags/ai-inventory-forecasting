---
trigger: model_decision
description: "Apply when touching authentication, tokens, secrets, tenancy, CORS, the ML service key, caches, or anything handling personal data."
---

# Security rules

Controls S1-S14 are specified in `docs/SECURITY.md`. Non-negotiables:

1. Passwords: bcrypt only (cost from config, default 12). Never log or return them.
2. JWT access token 15 minutes; refresh token opaque, hashed at rest, HTTP-only Secure SameSite cookie, rotated, revoked on logout.
3. Five failures in 15 minutes block an account for 15 minutes; responses are identical for unknown and known accounts.
4. Every query is filtered by `shopID` from the token; cross-shop access returns 404.
5. ML service: internal network only, requires `X-Internal-Key`, constant-time compare.
6. No external LLM in the deployed system; the LLM client works only with `APP_ENV=experiment` and only on synthetic or consented, anonymised notes.
7. Secrets only from environment or the host secret store; `.env` is ignored; no secrets in logs, tests or fixtures.
8. Personal data (names, phone numbers, customer names, exact locations) is removed from collected notes before storage. SUS data uses participant codes.
9. Service worker never caches authenticated responses beyond the dashboard and product list; caches are cleared on logout.
