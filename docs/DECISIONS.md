# DECISIONS (ADR log)

Status values: **Fixed** = decided in the thesis or by Jesse, do not change; **Proposed** = a design choice made while planning, change only by adding a new ADR. Fixed-stack ADRs reuse the justification already written in thesis 3.4.5 and 3.8 so the defence story stays consistent.

| ADR | Decision | Status |
|---|---|---|
| 001 | Next.js PWA front end, offline-first | Fixed |
| 002 | Go with Chi for the core API | Fixed |
| 003 | FastAPI (Python) for ML and extraction | Fixed |
| 004 | PostgreSQL | Fixed |
| 005 | REST + JSON, versioned `/api/v1`, OpenAPI as contract | Fixed (REST/JSON/versioning); Proposed (OpenAPI-first tooling) |
| 006 | Restock formulas live in Go; shared golden test vectors | Fixed (placement); Proposed (vectors) |
| 007 | Offline outbox in IndexedDB with `client_ref` idempotency | Fixed (behaviour); Proposed (mechanism) |
| 008 | Monorepo | Proposed |
| 009 | NUMERIC money and quantities, base-unit stock | Proposed |
| 010 | Auth: JWT access + opaque refresh cookie | Fixed (parameters assumed, A4-A7); Proposed (storage) |
| 011 | Go data access: pgx + sqlc; migrations with goose | Proposed |
| 012 | Scheduler in-process, plus internal trigger endpoint | Fixed (in Go API); Proposed (trigger endpoint) |
| 013 | Python packaging with uv and dependency extras | Proposed |
| 014 | Model artefacts and datasets are not committed | Proposed |
| 015 | Antigravity customisation uses `.agents/` rules and skills | Proposed |
| 016 | Hosting tiers and the ML service host | Proposed (thesis fixes Vercel, Render, Neon as candidates, final host to be confirmed) |

---

## ADR-001 Next.js PWA, offline-first (Fixed)

**Context.** Traders use low-cost phones with unreliable data (thesis Ch.1, NFR3, NFR7). **Decision.** Front end is a Next.js (App Router, TypeScript) application delivered as a PWA. **Justification (thesis 3.8).** A PWA installs from the browser with no app store, works on low-cost Android, and opens offline through a service worker; Next.js provides routing and fast first load on weak phones. **Consequences.** The offline-critical screens are client-rendered; the service worker is built with **Serwist** (`serwist@^9.2.0` + `@serwist/turbopack@^9.2.0` on Next.js 16 Turbopack): `next.config.ts` wraps the config with `withSerwist`, `app/serwist/[path]/route.ts` emits static SSG `/serwist/sw.js` via `createSerwistRoute({ swSrc: "app/sw.ts", useNativeEsbuild: true })` precaching the app shell and routes, and `SwProvider` registers `/serwist/sw.js` only in production with `reloadOnOnline={false}` to protect in-progress notes. Per `SECURITY.md` S14, `app/sw.ts` uses an explicit allow-list (`StaleWhileRevalidate` exclusively for `GET /api/v1/dashboard` and `GET /api/v1/products`, `NetworkOnly` for all other `/api/*` and cross-origin requests) and clears all Cache Storage caches on logout. Web manifest via `app/manifest.ts` with 192px/512px PNG and SVG icons. Design tokens and self-hosted Google Fonts (`Syne`, `Work_Sans`, `Fira_Code`) are specified in `docs/DESIGN_SYSTEM.md`. **Rejected.** React Native or Flutter (needs app store, not the thesis's choice); plain SPA (loses Next.js routing and rendering conveniences); `@serwist/turbopack/worker`'s `defaultCache` (its catch-all cross-origin rule violates S14).

## ADR-002 Go with Chi (Fixed)

**Decision.** Core API in Go using the Chi router. **Justification (thesis 3.4.5, 3.8).** Compiles to a single small binary that starts fast and uses little memory (suits free hosting), strictly typed (keeps stock records correct), handles many requests concurrently; Chi builds directly on the standard `net/http` package, which is why it was chosen over Gin. The API owns authentication, validation, the stock ledger and the restock calculations so every rule that changes data sits in one place. **Rejected.** Gin (thesis 1.5 mentioned "Chi or Gin"; 3.4.5 settles on Chi).

## ADR-003 FastAPI for ML (Fixed)

**Decision.** A separate Python FastAPI service for forecasting, extraction and the experiment LLM client. **Justification (thesis 3.8).** Transformers, Prophet and LightGBM are Python libraries; using them from Go would mean rewriting or wrapping them. FastAPI validates request/response bodies against typed schemas and produces an OpenAPI description, which is the contract between the two services. The service stores no data, is internal-only and keyed. **Consequences.** Two languages add integration cost, controlled by: only two back-end services; the DB is the single source of truth; three internal endpoints with contracts tested on both sides; one Compose file; scope rules (3.8). **Rejected.** Running models inside Go (ONNX or cgo): rewrites and risk, no thesis support.

## ADR-004 PostgreSQL (Fixed)

**Decision.** PostgreSQL as the only database. **Justification (thesis 3.5, 3.8).** The data is relational; a sale and its stock change must commit together or not at all; CHECK constraints stop negative stock; date functions build the daily series; can be hosted free. **Rejected.** SQLite or a document store (no transactions across rows with the same guarantees on the hosting path; not in thesis).

## ADR-005 REST + JSON, `/api/v1`, OpenAPI contract

**Decision.** Components talk only through REST/JSON. Public paths start `/api/v1` so later changes ship as a new version without breaking the installed app (thesis 3.4.10). The specs in `docs/api/` are the contract:
- **Go API → Web PWA:** `make gen-api-types` runs `cd apps/web && npm run gen:api` (`openapi-typescript ../../docs/api/openapi.api.yaml -o src/lib/api/schema.d.ts`) to generate TypeScript types from `docs/api/openapi.api.yaml`. Do not hand-write API response types in `apps/web`.
- **FastAPI ML service:** `make spec-diff` runs `scripts/spec_diff.py` against FastAPI's live `app.openapi()` and `docs/api/openapi.ml.yaml` (ignoring `info.version`, normalising OpenAPI 3.0.3 vs 3.1.0 nullability), failing CI (`ml` job) and `make check` on any path, method, security, or schema drift.
- **Spec linting:** `make spec-validate` runs `scripts/validate_specs.sh` (YAML, golden contracts, Redocly OpenAPI lint, and Mermaid diagram rendering).

**Consequences.** Contract changes need the `add-endpoint` skill, an edit to the YAML, regenerated TypeScript types (`make gen-api-types`), and green `make spec-validate spec-diff` in the same commit.

## ADR-006 Restock formulas in Go; golden vectors

**Decision.** Restock calculation is a Go package next to the stock data so no network call is needed when a sale is confirmed (thesis 3.4.5). The Python simulator re-implements the same rules for evaluation. `contracts/restock_golden_cases.json` holds the thesis worked examples and derived cases; both implementations must reproduce them. **Why.** Two implementations is a divergence risk; a shared vector file makes drift fail a test.

## ADR-007 Offline outbox

**Decision.** Notes typed offline are stored in IndexedDB (via `idb`) with a UUID `client_ref`, flushed FIFO when online, retried safely because the server dedupes on `UNIQUE(shop_id, client_ref)`. Background Sync is used where supported (Chrome on Android), with `online`/focus fallbacks elsewhere. Details in ARCHITECTURE.md section 8. **Why.** Matches thesis 3.4.5 and TC6/TC8; avoids duplicate transactions.

## ADR-008 Monorepo

**Decision.** One Git repository containing `apps/web`, `services/api`, `services/ml`, `db`, `infra`, `docs`, `contracts`. **Why.** One person, one Compose file, atomic contract changes across services, a single place for Antigravity to load context. **Cost.** Per-service CI path filters are needed. **Rejected.** Multi-repo (overhead for a solo project).

## ADR-009 Money and quantity types

**Decision.** Money is `NUMERIC(14,2)` in naira; in Go use integer kobo or `shopspring/decimal`, never `float64`. Quantities are `NUMERIC(12,3)` in the **base unit** (smallest unit sold), converted from larger units at confirmation. **Why.** Avoids float rounding in cost totals; fractional quantities exist ("half carton"). **Open point.** `cost_price` is stored per base unit (OPEN_QUESTIONS B6).

## ADR-010 Authentication

**Decision.** `POST /auth/login` returns a signed JWT access token (HS256, 15 min, claims: user id, shop id) and sets an opaque refresh token (30 days) in an HTTP-only, Secure, SameSite cookie. The refresh token is stored only as a SHA-256 hash in `refresh_tokens` so logout can revoke it. Passwords use bcrypt cost 12. Five failures in 15 minutes block the account for 15 minutes. **Status.** Numbers are the thesis's, flagged assumed (A4-A7). HS256 with a server-side secret is **[design]**; the thesis says only "signed JWT".

## ADR-011 Go data access and migrations

**Decision.** `pgx/v5` with `sqlc`-generated query code; schema changes with `goose` SQL migrations in `db/migrations`. **Why.** Type-safe queries without an ORM, explicit SQL for the transactional stock update and the daily series; goose is plain SQL and works with Neon. **Rejected.** GORM (hides transaction and locking behaviour that the thesis relies on).

## ADR-012 Scheduler

**Decision.** The nightly forecast and restock job runs inside the Go API (thesis 3.4.5) with `robfig/cron`, default 02:00 Africa/Lagos (assumed, OPEN_QUESTIONS B8). `POST /internal/jobs/nightly` (internal key) triggers it on demand. **Why.** Free web hosts such as Render spin down after 15 minutes without traffic, so an in-process timer would not fire; an external cron (for example a GitHub Actions schedule) calls the endpoint. The job is idempotent per (product, `made_on`).

## ADR-013 Python packaging

**Decision.** `uv` with `pyproject.toml`; dependency groups: base (serving), `forecast`, `nlp`, `llm`, `dev`. **Why.** The Docker image for serving does not need Prophet or training stacks unless it ships the forecast models; CI installs only what it tests. Library versions are pinned by lockfile and match the Docker image (thesis 3.6.1).

## ADR-014 Artefacts not in Git

**Decision.** Raw datasets, processed data and model binaries are gitignored. Releases are published as GitHub Release assets or a Kaggle dataset and fetched with `make fetch-models`. Run records (JSON) and report CSVs **are** committed. **Why.** Repository size; Favorita is large and has Kaggle terms.

## ADR-015 Antigravity customisation layout

**Decision.** Use `.agents/` (the current default; `.agent/` is a recognised legacy name) with `AGENTS.md`, flat `.agents/rules/*.md` with valid `trigger` frontmatter, and multi-step procedures as **skills** under `.agents/skills/<name>/SKILL.md`, because Antigravity documents workflows as deprecated in favour of skills. Legacy `.agents/workflows/*.md` copies are generated from the skills by `scripts/sync_workflows.py` so older Antigravity builds still get slash commands. Verified 9 Dec 2026; see README section "What was verified".

## ADR-016 Hosting

See DEPLOYMENT.md for the options table. **Decision.** Three tiers: (0) Docker Compose on Jesse's laptop is always the guaranteed demo path (thesis fallback); (1) Vercel + Render + Neon from the thesis for the PWA, Go API and database; (2) the **ML service needs more than 512 MB RAM** (XLM-R-base weights alone are about 1.1 GB in fp32, an estimate from its roughly 278 million parameters), so it cannot run on Render's free 512 MB web service and needs a different free host or the laptop. Final host is confirmed in epic E12.

**ADR-016 Addendum (29 Dec 2026 — E12-S3 confirmed host & same-origin proxy):** Confirmed **Tier 0 (Docker Compose on Jesse's laptop + HTTPS tunnel via `make tunnel`)** as the primary deployment for the 4–10 Jan trader usability sessions and defence demo. Next.js (`apps/web/next.config.ts`) now proxies `/api/v1/*` and `/healthz` to `http://api:8080` so the browser uses a single HTTPS origin (`NEXT_PUBLIC_API_BASE_URL=""`), resolving `OPEN_QUESTIONS.md` `C5` (`SameSite=Lax; Secure; HttpOnly` refresh cookies work natively with zero CORS complexity) while keeping the `ml` container strictly isolated on the internal Compose `backend` network (thesis §3.4.5, `TC13`). Verified live over public HTTPS (`200 OK` on `/`, `/healthz`, `/manifest.webmanifest`, `/serwist/sw.js`, and proxied `/api/v1/auth/login` with `Set-Cookie`).
