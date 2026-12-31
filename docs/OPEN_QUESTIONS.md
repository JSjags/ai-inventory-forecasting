# OPEN_QUESTIONS

Nothing here changes the thesis. Section A lists values Chapter 3 states but Jesse has not yet confirmed; they are used **exactly as written** and live in [`contracts/assumptions.yaml`](../contracts/assumptions.yaml). Sections B-E are gaps or inconsistencies found while planning. Tick the box and fill "Decision" when resolved; if an answer changes the thesis text, update the thesis first, then this repo.

Legend: **Default** = what the repo does until you decide. **Blocks** = first epic that needs the answer.

## A. Assumed values from Chapter 3 to confirm

| ID | Question | Thesis | Default used (as written) | Blocks | Decision |
|---|---|---|---|---|---|
| A1 | Notes split: ~200 English, ~200 Pidgin, ~100 mixed (total ~500; at least a third, ~170, collected)? | 3.5.5 | 200/200/100 | E06 | [x] Confirmed as written (31 Dec 2026) |
| A2 | Near-duplicate threshold Jaccard 0.8 on word sets? | 3.5.5 | 0.8 | E06 | [x] Confirmed as written (31 Dec 2026) |
| A3 | Who is the second annotator (labels a random 20% blind; pilot of 30)? | 3.5.5 | not named | E06 (needed by 13 Dec) | [ ] Process confirmed (31 Dec 2026); person TBD |
| A4 | bcrypt cost 12? | 3.4.11 | 12 | E02 | [x] Confirmed as written (31 Dec 2026) |
| A5 | Access token 15 minutes? | 3.4.11 | 15 | E02 | [x] Confirmed as written (31 Dec 2026) |
| A6 | Refresh token 30 days? | 3.4.11 | 30 | E02 | [x] Confirmed as written (31 Dec 2026) |
| A7 | Lockout: 5 failed logins within 15 minutes block 15 minutes? | 3.4.11 | 5 / 15 / 15 | E02 | [x] Confirmed as written (31 Dec 2026) |
| A8 | Extraction seeds 42, 43, 44? | 3.6.2 | 42, 43, 44 | E07 | [x] Confirmed as written (31 Dec 2026) |
| A9 | Forecasting seed 42? | 3.6.1 | 42 | E05 | [x] Confirmed as written (31 Dec 2026) |
| A10 | Timeouts 5 s for `/extract`, 2 min for `/forecast` batch? Note NFR2 asks extraction under 2 s on the project server, so 5 s is the client limit, not the target. | 3.4.10, 3.4.11 | 5 s / 120 s | E08, E09 | [x] Confirmed as written (31 Dec 2026) |
| A11 | Peak milk example figures (₦30,000 per carton, σe 2, forecasts 5,4,4,5,6,7,5,4,4) are "illustrative"; keep them as the unit-test vector? | 3.6.3 | yes | E10 | [x] Confirmed as written (31 Dec 2026) |
| A12 | Likely-stockout rule for the sensitivity run: 2+ zero-sales open days, item sold on at least 95% of open days in training, replace by the mean of the same weekday over the previous 4 weeks? | 3.7.3 | as stated | E10 (first to be dropped) | [x] Confirmed as written (31 Dec 2026) |

## B. Gaps and inconsistencies in the document (design additions are marked DERIVED)

| ID | Finding | Where | What the repo does meanwhile | Decision |
|---|---|---|---|---|
| B1 | **Timeline slip.** Table 3.1/3.2 start Sprint 1 on 23 Nov 2026 and end Sprint 4 on 20 Dec, but nothing is built as of 9 Dec. | 3.2.3, 3.2.4 | ROADMAP.md compresses five sprints into 9 Dec - 10 Jan with gates. Consider updating Table 3.1/3.2 in the thesis so the panel and Chapter 4 describe the real schedule. | [ ] |
| B2 | **Deadline wording.** Objectives and Limitations say "project deadline in February 2027"; the Miva cycle ends 26 Mar 2027 and Chapter 4 is due 11 Jan 2027. | 1.3, 1.6 vs brief | Plan uses 11 Jan and 26 Mar as the hard dates; "final submission in February" kept as stated and flagged. | [ ] |
| B3 | **Cold-start cannot be driven by the documented `/forecast` body.** Rule 1 (forecast = expected weekly sales ÷ 7 before the first sale) needs `expected_weekly_sales`, which the example request does not carry; and weekly retraining on a shop's data (3.6.1) has no endpoint in Table 3.8. | 3.4.10 vs 3.6.1 | OpenAPI adds an optional `expected_weekly_sales` per series and `method`/`limited_history` per result; retraining is an internal job in E09, endpoint left out until needed. | [ ] |
| B4 | **Internal endpoint count.** 3.4.5 says the ML service exposes "two internal endpoints"; 3.8 says "three internal endpoints in Table 3.8" (`/extract`, `/forecast`, `/health`). | 3.4.5 vs 3.8 | Three, as Table 3.8 lists. | [ ] |
| B5 | **Table 3.8 omits** logout (3.4.11: "logging out clears it"), shop settings (service level and restock interval are changeable, 3.6.3 and 3.7.3), and a way to trigger the nightly job on hosts that sleep. | 3.4.10 | Added as `x-derived` operations: `POST /auth/logout`, `GET/PATCH /shop`, `POST /internal/jobs/nightly`. | [ ] |
| B6 | **Which unit is `cost_price` in?** Table 3.7 has `unit`, `cost_price`, `unit_conversions`, but the example prices a **carton** (₦30,000) while selling by the **pack** (₦2,500). Also the example's per-pack cost (₦30,000 ÷ 12 = ₦2,500) equals the TC1 selling price (₦2,500), i.e. zero margin; fine for an illustration but odd on screen. | 3.6.3, 3.4.6 | `cost_price` and `selling_price` per **base unit**; `purchase_unit` column added (DERIVED); the UI lets a trader type a cost per carton and converts. Demo data uses a margin. | [ ] |
| B7 | **Table 3.7 omits** attributes required elsewhere: `forecasts.model_version` (3.6.1), `products.opening_stock` (FR2), `restock_recommendations.limited_history` flag (3.6.3), `received_on`, a stock-adjustments entity (3.4.10), refresh-token storage and login-attempt tracking (3.4.11), note statuses beyond pending/confirmed. | 3.4.8 | All added in `docs/schema/schema.draft.sql`, tagged DERIVED. Consider adding them to Table 3.7. | [ ] |
| B8 | **Nightly run time** is not stated. | 3.4.7 | 02:00 Africa/Lagos, configurable. | [ ] |
| B9 | **Offline confirmation.** NFR3 says notes are queued offline, but extraction needs the server, so the draft can only be confirmed after sync. The thesis does not say whether confirming and manual entries also work offline. | 3.4.5, TC8 | Raw notes queue offline; drafts are confirmed online; manual entries are also queued with an idempotency key (DERIVED). | [ ] |
| B10 | **ROP trigger wording.** 2.2.7 says an order is recommended "when the stock on hand falls to or below the ROP"; 3.6.3 (the build spec) uses stock **position** (on hand + on order). | 2.2.7 vs 3.6.3 | Uses 3.6.3. | [ ] |
| B11 | **SS rounding is asymmetric** in the worked example: SS is rounded up (4.67 → 5) for the ROP, but the 9.9 buffer inside Q is not rounded. | 3.6.3 | Implemented exactly so and tested (RESTOCK_LOGIC.md section 2). | [ ] |
| B12 | **Data series after 8 weeks cannot occur in the evaluation.** The deployed model path starts only after 8 weeks of a shop's sales, but the prototype is not deployed to traders and sessions last days. The SUS task "find out what the app recommends restocking" needs a recommendation to exist. | 3.6.1, 3.7.4, 1.6 | Usability sessions use a **seeded demo shop** (history generated from Favorita-style series) plus the cold-start path via `expected_weekly_sales` for new products. The thesis should say so in Chapter 4. | [ ] |
| B13 | **"Multilingual" is English + Nigerian Pidgin only**; Yoruba, Hausa, Igbo are future work. Title and `preferred_language` suggest more. | 1.5 | Scope held to English, Pidgin and mixed; UI text in English. | [ ] |
| B14 | **Pidgin spelling of the example question** ("Wetin I go buy this week?") is optional-feature text only; no UI strings in Pidgin are specified. | 3.4.1 | English UI. A Pidgin UI is a stretch, not planned. | [ ] |
| B15 | **Two LLM roles in the doc**: Gemini for the extraction experiment only, an "external LLM API" also for the optional Q&A (1.5). NFR5 forbids traders' real notes going to any external LLM in the deployed prototype. | 1.5, NFR5 | LLM client is **disabled by default and in deployment**; only the experiment runner enables it. The optional Q&A (E15) would send forecast/stock context, not raw notes, and needs your explicit approval. | [ ] |
| B16 | **`E00-S1` host `/health` vs internal-only `ml` contradiction.** `E00-S1` asks for both `GET http://localhost:8000/health` returning 200 and `curl` from the host failing because `ml` is internal-only. | `docs/tasks/E00-repo-infra.md` | Keep `ml` internal-only (`expose: ["8000"]`, no host port); verify `http://ml:8000/health` returns 200 inside the Compose network (`ml` healthcheck / `docker compose exec`) and host `curl http://localhost:8000/health` fails. | [x] Resolved in E00-S1 |
| B17 | **`NoteConfirm` breaks expense notes.** `schema.draft.sql` enforces `product_id IS NULL` for `expense` transactions and allows `quantity`/`unit` to be NULL, while `openapi.api.yaml` `NoteConfirm.entries` marks `quantity` and `unit` required on every entry. | `docs/api/openapi.api.yaml` vs `schema.draft.sql` | Updated `openapi.api.yaml` and `internal/notes/service.go` so `sale`/`purchase` require `[product_id, quantity, unit]` and `expense` requires `[amount]` with `product_id IS NULL`. | [x] Resolved in E08-S4 |
| B18 | **Singular `ConfirmResult.recommendation` on multi-item notes.** One note can produce multiple transactions (`ConfirmResult.stock` is an array; TC2 splits two items), yet `ConfirmResult.recommendation` is singular and would drop a second triggered recommendation. | `docs/api/openapi.api.yaml` | Kept singular `recommendation` and added additive `x-derived` `recommendations` array so all triggered recommendations are returned without breaking single-item consumers. | [x] Resolved in E08-S4 |
| B19 | **No `GET /api/v1/notes` for offline-synced drafts.** `ARCHITECTURE.md` §8 shows synced offline notes landing in a "Needs confirmation" list, but `openapi.api.yaml` has no `GET /api/v1/notes` endpoint to reload unconfirmed drafts after a page reload. | `docs/api/openapi.api.yaml` vs `ARCHITECTURE.md` §8 | Added `x-derived` `GET /api/v1/notes?status=&limit=` returning `NoteSummary[]` and wired it to the PWA Needs confirmation queue. | [x] Resolved in E08-S2 / E11-S4 |
| B20 | **Minor OpenAPI vs schema mismatches.** (a) `POST /auth/register` omits `Set-Cookie` refresh header and `shop.location` (and `ShopUpdate` omits `location`, leaving `shops.location` unwritable); (b) `ProductCreate`/`ProductUpdate` lacks `maximum: 60` on `lead_time_days` (`CHECK BETWEEN 1 AND 60`); (c) `POST /notes/{id}/confirm` omits `409 Conflict` for already-confirmed/discarded notes. | `docs/api/openapi.api.yaml` vs `schema.draft.sql` | Added `409` to `POST /notes/{id}/confirm` in E08-S4 and enforced `lead_time_days` 1..60 in Go/UI; `location` remains read-only unless needed. | [x] Resolved in E02/E03/E08 |
| B21 | **OpenAPI 3.0.3 vs FastAPI 3.1.0 for `make spec-diff`.** `openapi.ml.yaml` uses OpenAPI 3.0.3 (`nullable: true`), while FastAPI >= 0.115 emits OpenAPI 3.1.0 (`anyOf` nulls, auto `HTTPValidationError`, different `info.title`). | `docs/api/openapi.ml.yaml` vs `services/ml/app/main.py` | Semantic schema/path/security comparison implemented in `scripts/spec_diff.py` and wired into `make check` and CI. | [x] Resolved in E00-S4 |
| B22 | **`ADR-013` (`uv` + lockfile) vs `Makefile` and `services/ml/Dockerfile`.** `ADR-013` and `coding-python.md` mandate `uv` and a pinned lockfile shared with Docker, but `Makefile` and Dockerfile currently use `pip` with no `uv.lock`. | `Makefile`, `services/ml/Dockerfile`, `DECISIONS.md` | Switched `Makefile` and `services/ml/Dockerfile` to `uv` + committed `services/ml/uv.lock`. | [x] Resolved in E00-S2 |
| B23 | **`.gitignore` hides required committed manifests.** `services/ml/data/notes/*` ignores `services/ml/data/notes/MANIFEST.json` (E06-S5), and `services/ml/models/*` prevents `!services/ml/models/**/manifest.json` from matching nested folders. | `.gitignore`, `E06-S5`, `ML_PLAN.md` | Explicit un-ignore rules added in `.gitignore`. | [x] Resolved in E00-S2 |
| B24 | **No route to discard/delete unconfirmed notes.** `schema.draft.sql` defines note status `discarded` (`CHECK (status IN ('pending','drafted','confirmed','discarded'))`), but Table 3.8 / `openapi.api.yaml` omitted an endpoint for traders to delete accidental or stale drafts in the "Needs confirmation" queue. | `docs/api/openapi.api.yaml` vs `schema.draft.sql` | Added `x-derived` `DELETE /api/v1/notes/{id}` (`operationId: discardNote`) that marks `pending`/`drafted` notes as `discarded` (`204`), rejects `confirmed` notes with `409` to protect the append-only ledger, and wired a Delete button into `/notes`. | [x] Resolved in E08 / E11 |

## C. Environment and hosting

| ID | Question | Why it matters | Default |
|---|---|---|---|
| C1 | Which host runs the **ML service**? AfroXLMR plus PyTorch will not fit Render's free 512 MB web service. | NFR2, NFR6, 3.4.5 ("not reachable from the internet") | **Confirmed (ADR-016 addendum, 29 Dec 2026):** Tier-0 Docker Compose on Jesse's laptop + `make tunnel` HTTPS proxy; `ml` stays internal-only. |
| C2 | Render's free web services spin down after 15 minutes and cost about one minute to wake; free Render Postgres expires after 30 days; Neon free Postgres scales to zero after 5 minutes. Acceptable for sessions? | scheduled job reliability, session flow | Avoided in Tier-0 laptop Compose; Neon + external cron (`nightly.yml`) remains documented if Tier-1 is later used. |
| C3 | Free-tier terms change; the thesis says the final host is "confirmed when the system is deployed". Confirm the host by 28 Dec. | 3.8 | **Confirmed (29 Dec 2026):** Tier-0 Compose + `make tunnel` (ADR-016 addendum). |
| C4 | Is a public domain/HTTPS required for the trader sessions (NFR4 says all traffic uses HTTPS)? | Service worker requires HTTPS except on localhost | **Verified (29 Dec 2026):** `make tunnel` provides live TLS HTTPS over a single origin for PWA + API. |
| C5 | **Cross-site `SameSite=Lax` refresh cookie on Vercel + Render (Tier 1).** `SECURITY.md` S3 specifies `SameSite=Lax; Secure`, which browsers strip on cross-site `POST /api/v1/auth/refresh` between `*.vercel.app` and `*.onrender.com`. | Auth refresh fails in hosted Tier 1 unless same-origin | **[x] Resolved (29 Dec 2026):** `apps/web/next.config.ts` now proxies `/api/v1/*` to `API_INTERNAL_URL` with empty `NEXT_PUBLIC_API_BASE_URL`, making auth cookies same-origin across localhost, `make tunnel`, and Vercel. |

## D. Process and people

| ID | Question | By |
|---|---|---|
| D1 | Supervisor approval of study design and consent form **before any participant is contacted** (3.9). Send on 9-13 Dec. | 13 Dec |
| D2 | Kaggle account, token and acceptance of Favorita competition rules; Gemini API key (free tier); Colab/Kaggle GPU quota. | 11 Dec |
| D3 | How many traders (5-10), who, where, and which phones? Pidgin explanation of the information sheet. | 20 Dec |
| D4 | Will Miva accept SUS sessions finishing after 11 Jan if recruiting slips (G5)? Ask the supervisor early. | 20 Dec |
| D5 | Data retention: delete data after assessment, keep anonymised notes only for consenting participants (3.9). Who holds the password-protected store? | 20 Dec |

## E. Capacity and scope

| ID | Question | Default |
|---|---|---|
| E1 | Real weekly capacity for 9 Dec - 10 Jan (the plan assumes about 5-6 h on weekdays, 3-4 on weekends, with agents drafting). | as stated |
| E2 | Real-time features (live dashboard push) and the optional RAG Q&A are **not in the evaluated scope**. Do you want them as stretch after 11 Jan? | stretch epic E15, off by default |
| E3 | Git remote and CI: create `JSjags/ai-inventory-forecasting` on GitHub (private) and enable Actions? | [x] Created & pushed `https://github.com/JSjags/ai-inventory-forecasting` (28 Dec 2026) |
