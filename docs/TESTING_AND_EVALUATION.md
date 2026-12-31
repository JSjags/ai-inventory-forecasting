# TESTING_AND_EVALUATION

Source: thesis 3.7 (Tables 3.11-3.13, Equations 3.4-3.10), 3.2.1 (measures fixed in advance), 3.4.11. Two different things live here: **software testing** (does the system do what Table 3.4 says) and **research evaluation** (the five objective-level experiments). Both feed Chapter Four.

## 1. Test pyramid

| Level | Tool | Scope | Runs on |
|---|---|---|---|
| Go unit + integration | `go test` (standard `testing`, plus `testcontainers-go` for a real PostgreSQL) | auth, products, stock ledger, notes, restock, scheduler | every push |
| Python unit | `pytest` | features (no-leakage), metrics, restock simulator, cold-start methods, API schemas | every push |
| Contract | OpenAPI lint; FastAPI generated spec diffed against `docs/api/openapi.ml.yaml`; Go handlers tested against `openapi.api.yaml` | both services | every push |
| Golden vectors | Go and Python both load `contracts/restock_golden_cases.json` | restock logic | every push |
| Web unit | Vitest | outbox, number formatting, API client | every push |
| End-to-end | Playwright (Chromium, mobile viewport, offline emulation) against Docker Compose | TC1-TC9, TC11, TC12 flows | nightly + before milestones |
| Manual | test sheet | TC14 (SUS), device check on a low-cost Android with Chrome (NFR7), Lighthouse PWA audit | M4, M5 |

Definition: a test case **passes only if the actual result matches the expected result and the acceptance criterion is met** (thesis 3.7.4). Each FR has at least one test case with expected and actual result recorded for Chapter Four.

## 2. Functional test cases (thesis Table 3.11) and where to automate them

| ID | Scenario | Expected | Acceptance | Level |
|---|---|---|---|---|
| TC1 | Normal Pidgin sale "I don sell 4 pack Peak milk, 2,500 each" | Draft shows Peak milk, 4, pack, ₦2,500, ₦10,000 | all fields correct; nothing saved before confirm | e2e (+ mock extractor), unit for span conversion |
| TC2 | Wrong extraction "sold 2 milo 3 bread" returned as one item | trader splits and corrects on confirmation screen | only corrected entries saved, stock matches | e2e |
| TC3 | Unknown item | trader asked to choose or add product | no transaction without valid product | Go integration |
| TC4 | Missing value "sold 3 bread" (no price) | price filled from selling price, marked for checking | cannot confirm until product, quantity, unit present | Go + e2e |
| TC5 | Invalid input: empty note, quantity −2 or "abc" | 400 or 422, plain message | nothing saved, message shown | Go + e2e |
| TC6 | Same note twice with same `client_ref` | second returns first result | exactly one note, one set of transactions, one stock change | Go integration |
| TC7 | Sale of 10 packs with stock 6 | 422, offered purchase or adjustment | stock never below zero | Go integration + DB constraint |
| TC8 | Offline note, then connection returns | queued, "waiting to sync", then sent | every queued note arrives once, in order, no duplicates | Playwright offline |
| TC9 | ML service stopped during submission | after one retry 503, manual form opens | sale can still be recorded, app does not crash | Go + e2e |
| TC10 | ML service stopped during nightly run | previous forecasts kept, seasonal naive used, error logged | dashboard still shows a restock list next morning | Go integration |
| TC11 | Wrong password six times in 15 minutes | 401 general message; further attempts blocked 15 min | no token issued | Go integration |
| TC12 | Expired, missing or altered token; other shop's product | 401 + refresh attempt then login; 404 for other shop's product | no protected data returned | Go integration |
| TC13 | `/extract` without internal key | 401 | ML service unusable from outside | pytest |
| TC14 | 5-10 retailers do four tasks and SUS | scores from Eq 3.10 | mean SUS at least 68 | manual |

Additional automated tests we add (not in the thesis table, needed for its rules): stock invariant query returns zero rows after random operation sequences; cold-start stage transitions; lead-time learning (after 3 actual lead times use max(entered, mean) rounded up); unit conversion (2 cartons adds 24 packs); NFR5 config test (LLM client is disabled when `APP_ENV` is not `experiment`).

## 3. Research evaluation protocol

| Objective | Procedure | Equations | Output files |
|---|---|---|---|
| O1 Architecture | functional tests TC1-TC13 against FR table | pass rate = passed ÷ total × 100 | `reports/tests/functional_results.csv` |
| O2 Forecasting | fixed split; rolling origin (14-day forecast every 7 days) on test; MAE/RMSE excluding closed days; by horizon band and family; Wilcoxon on per-item MAE at 5% | 2.4, 2.5 | `reports/forecast/predictions.csv`, `metrics.csv` |
| O3 Extraction | same test notes for both models; seqeval entity-level exact match; micro and per-entity, per language, per source; cost per 1,000 notes; median and p95 latency | 3.4-3.7 | `reports/extraction/predictions_<model>.csv` |
| Annotation quality | 20% blind second annotator; token-level Cohen's kappa; entity-level F1 between annotators | 3.1 | `reports/annotation/agreement.json` |
| O4 Restock | day-by-day simulation, 100 items, 61 days, identical demand and lead times; base case L=2, R=7, z=1.65; repeat L=1 and L=5; random lead time scenario; sensitivity run | 3.3, 3.8, 3.9 | `reports/simulation/log.csv` |
| O5 Usability | 5-10 traders; four tasks (add a product, record a sale in own words in English or Pidgin, record a purchase, find the restock advice); task completion and time; ten-item SUS | 3.10; mean ± t × s ÷ √n | `reports/usability/participants.csv` |

Rules: measures and success criteria are those in Table 3.13 and were fixed before experiments; the test period and test notes are used once; all reported numbers are regenerated by `make report` from the CSVs; results are reported **in full, including any case where the proposed method does not beat its baseline** (3.9).

## 4. Performance checks

- NFR2: extraction under 2 s per note on the project server. Measure on the machine that actually serves the sessions; report median and p95 for both extractors (3.7.2). Record the hardware.
- Nightly job: log duration per shop; the 2-minute `/forecast` batch limit must hold for the demo shop's product count.
- PWA: Lighthouse PWA/performance run on a throttled mobile profile at M4.

## 5. CI (GitHub Actions, `.github/workflows/ci.yml`)

Path-filtered jobs (`dorny/paths-filter`) run on push/PR to `main` (and all jobs on `workflow_dispatch`): `api` (`go vet`, `go test -race`, `golangci-lint` with Postgres 17 service), `ml` (`uv sync --frozen`, `ruff`, `mypy`, `pytest`, plus `make spec-diff` once E00-S4 lands), `web` (`typecheck`, `lint`, `vitest`, `next build`), and `contracts` (`scripts/validate_specs.sh` + `gitleaks`). Nightly `e2e` (Compose + Playwright) is added in E12. Once the GitHub remote is created (`OPEN_QUESTIONS E3`), protect `main` so failing checks block merge. `make check` runs the same checks locally.

## 6. Evidence for Chapter Four

Keep: the filled Table 3.11 (`reports/tests/functional_results.csv`), extraction latency measurements (`reports/tests/extraction_latency.json` & `.csv`, NFR2; re-run with `ML_MODE=model` after E07 AfroXLMR release), `go test`/`pytest` summaries, the run-record JSON for each experiment, the SUS participant CSV (participant codes only), screenshots of the confirmation and dashboard screens, the throttled mobile Lighthouse report (`reports/lighthouse/mobile_audit.json`), and the real-device Android Chrome PWA install record (Xiaomi Redmi Note 12, verified 31 Dec 2026). See THESIS_MAPPING.md.
