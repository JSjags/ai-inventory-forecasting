# E09 · Forecast service and nightly scheduler

- **Track:** Platform + ML
- **Target:** Sprints 2-3 (21 Dec - 3 Jan)
- **Traces to:** FR7, TR4, TR7, TR9, TR12
- **Depends on:** E03; E05 for the real model (seasonal naive works without it)

**Goal.** Every product gets daily forecasts every night, with the right method for its history and a safe fallback.

> Test cases: TC10.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E09-S1 Daily series and sigma_e

*As the system, I build each product's daily series and its forecast error spread.*

- [x] SQL: per shop, per product, `SUM(quantity_base)` of confirmed sales by day in the shop timezone, zero-filled in Go
- [x] sigma_e = std of (actual - 1-day-ahead forecast) over the last 28 days from stored forecasts; fallback to std of daily sales over 28 days until 28 errors exist (3.6.3)
- [x] Unit tests with hand-built sales and forecast fixtures

## E09-S2 Cold-start forecasting in /forecast

*As the ML service, I choose the method by history length.*

- [x] Rules per thesis 3.6.1: expected weekly sales / 7 until first sale (needs optional `expected_weekly_sales`, OPEN_QUESTIONS B3); average daily sales to one week; seasonal naive from one to eight weeks; chosen model from eight weeks
- [x] No figure and no sales: no forecast and a `needs_more_sales` result
- [x] Response carries `method` and `limited_history`; `model_version` from the manifest
- [x] pytest for each stage boundary (day 0, first sale, 7 days, 8 weeks)

## E09-S3 Go seasonal naive fallback

*As the Go API, I can forecast alone if the ML service fails.*

- [x] `internal/forecast/naive.go` implements Eq 2.6 with m=7; test vectors shared with the Python version in `contracts/`
- [x] On `/forecast` failure or 2-minute timeout (A10): previous forecasts kept, naive used for affected products, failure logged (TC10)

## E09-S4 Scheduler

*As a trader, I find a fresh restock list each morning.*

- [x] `internal/scheduler` runs the nightly job at `NIGHTLY_CRON` (default 02:00 Africa/Lagos, OPEN_QUESTIONS B8), batching `/forecast` calls, horizon = max(L+R) in the shop
- [x] `POST /internal/jobs/nightly` (internal key) triggers it on demand; `SCHEDULER_ENABLED=false` disables the timer for sleeping hosts
- [x] Idempotent per product and day (unique `forecasts` constraint); duration logged
- [x] Weekly retrain job for products with 8+ weeks of data (internal, no public endpoint)

## Docs to update when this epic changes anything

- docs/ARCHITECTURE.md sections 6, 9
- docs/api/openapi.ml.yaml
- docs/OPEN_QUESTIONS.md B3, B8
