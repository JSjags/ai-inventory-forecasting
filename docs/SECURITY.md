# SECURITY

Source: thesis 3.4.3 (NFR4, NFR5), 3.4.11, 3.9. Threat model is deliberately small: a prototype evaluated in a controlled setting with real but anonymised trader data.

## 1. Controls (all required)

| # | Control | Spec | Test |
|---|---|---|---|
| S1 | Passwords stored only as **bcrypt** hashes, cost 12 (A4) | `golang.org/x/crypto/bcrypt`; never log passwords (`internal/auth`) | unit + integration (E02) |
| S2 | Access token: signed JWT, 15 min (A5), claims `sub` (user id), `shop_id`, `exp`; HS256 with `JWT_SECRET` (32+ random bytes, env), 30 s leeway | `internal/httpx.RequireAuth` verifies signature and expiry on protected routes | `TestTC12_AuthMiddlewareLeewayAndRejections` |
| S3 | Refresh token: opaque 256-bit random value, 30 days (A6), **HTTP-only, Secure, SameSite=Lax** cookie scoped to `/api/v1/auth`; stored only as SHA-256 hash; rotate on use (reuse revokes user token family); logout revokes | `refresh_tokens` table (`internal/auth`) | `TestFR1_RegisterLoginRefreshAndLogout` |
| S4 | Lockout: 5 failed logins in 15 minutes block that account for 15 minutes (A7); error text is generic (401) and the same for unknown identifiers; successful login does not reset window | `login_attempts` table (`internal/auth`) | `TestTC11_LoginLockout` |
| S5 | **Tenant isolation:** every query filters by `shop_id` from the token; another shop's resource returns 404 | repository functions take `shopID` as a required argument; no query without it | `TestTC12_CrossShopProductReturns404` + `TestNFR4_TenantRepositoryMethodsRequireShopID` |
| S6 | HTTPS everywhere; HSTS on the web host; cookies `Secure` | host config | manual |
| S7 | ML service **not reachable from the internet**; rejects requests without `X-Internal-Key` (constant-time compare) | private Compose network; key from env | TC13 |
| S8 | Input validated in the Go API before the DB; DB constraints are the second check (non-negative stock, shapes) | `go-playground/validator` or hand-written | TC5, TC7 |
| S9 | Uniform error JSON; no stack traces or SQL in responses; unexpected 500s logged server-side | `internal/httpx` | unit |
| S10 | CORS: allow only the PWA origin(s) from env; credentials allowed only for them | `go-chi/cors` | integration |
| S11 | Rate limiting on auth routes (in addition to lockout) | `go-chi/httprate`, per IP | integration |
| S12 | Secrets only in environment variables or the host's secret store; `.env` is gitignored; `.env.example` has placeholders | pre-commit secret scan (gitleaks) | CI |
| S13 | Dependency hygiene: `govulncheck`, `pip-audit`, `npm audit` in CI (report-only at first) | CI | CI |
| S14 | Service worker: precache only the app shell and static assets; **never cache authenticated API responses beyond the dashboard and product list**, clear caches on logout; no tokens in IndexedDB (access token in memory, refresh in cookie) | Serwist runtime caching rules | e2e |

## 2. Privacy (NFR5, thesis 3.9)

- Nigeria Data Protection Act 2023 is the cited framework (Federal Republic of Nigeria, 2023): lawful, clear purpose, minimal data.
- Names, phone numbers, customer names and exact shop locations are removed from collected notes **before** storage.
- SUS responses use participant codes.
- **No external LLM in the deployed system.** `LLM_COMPARISON_ENABLED` defaults to `false`; the Gemini client is imported only by the experiment runner. A startup check in the ML service fails if `APP_ENV=production` and the flag is true.
- Only synthetic notes and anonymised notes from consenting participants may be sent to Gemini (the free tier may use content to improve Google's products, 3.9).
- Informed consent recorded before any data collection; participants can withdraw at any time. Study design and consent form approved by the supervisor before any participant is contacted.
- Data is kept in password-protected storage and deleted after assessment, except anonymised notes of participants who agree to retention.

## 3. Secrets inventory

| Name | Used by | Notes |
|---|---|---|
| `JWT_SECRET` | api | generate with `openssl rand -base64 48` |
| `INTERNAL_API_KEY` | api, ml | same value in both |
| `DATABASE_URL` | api | Neon URL in hosted mode |
| `GEMINI_API_KEY` | ml (experiment only) | never set in deployment |
| `KAGGLE_USERNAME`, `KAGGLE_KEY` | ml data download | local only |
| `HF_TOKEN` (optional) | ml | only if a model download needs it |

## 4. Abuse and failure cases to test beyond the thesis table

Oversized note text (cap 1,000 chars); control characters in names; negative or zero prices; a note submitted for another shop's `client_ref` (must not leak the other shop's result); refresh-token reuse after rotation (revoke the family); clock skew on JWT expiry (allow 30 s leeway).

## 5. Not in scope

Formal penetration test, SOC-style monitoring, multi-user shops/roles (prototype: one user owns one shop, so 403 is only needed for future roles; the error code is still implemented).
