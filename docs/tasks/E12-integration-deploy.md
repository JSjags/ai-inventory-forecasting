# E12 · Integration, functional testing and deployment

- **Track:** Platform
- **Target:** Sprint 3 (28 Dec - 3 Jan)
- **Traces to:** O1, NFR2, NFR6, NFR8, all TCs
- **Depends on:** E02-E11

**Goal.** A complete prototype on a reachable environment, all functional test cases executed and recorded.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E12-S1 End-to-end suite

*As the researcher, I need executed test cases for Chapter 4.*

- [x] Playwright suite against the Compose stack with the real ML service and a small test model or the mock for TC1-TC13
- [x] `reports/tests/functional_results.csv` filled by a script with id, expected, actual, pass/fail
- [x] Failure injection scripts: stop `ml` during submission (TC9) and during the nightly run (TC10)

## E12-S2 Demo data and smoke

*As the researcher, I need a seeded shop for sessions.*

- [x] `make seed-demo` creates a demo trader and shop, 8-12 products with sensible margins, and 8+ weeks of plausible sales so recommendations and forecasts show (OPEN_QUESTIONS B6, B12)
- [x] `make smoke` checks health, login, one note, dashboard and restock list

## E12-S3 Deployment

*As the researcher, I need participants to reach the app over HTTPS.*

- [x] Decide the host per DEPLOYMENT.md and record it (ADR-016 addendum); web, API and DB reachable over HTTPS; ML service key-protected and internal-only (`make tunnel` + Next.js same-origin `/api/v1/*` proxy verified 29 Dec 2026)
- [x] `.github/workflows/nightly.yml` (if a sleeping host) calls `/internal/jobs/nightly`
- [x] Fallback verified: full stack on a laptop plus tunnel (`make tunnel` verified `200 OK` on `/`, `/healthz`, `/manifest.webmanifest`, `/serwist/sw.js`, and proxied `/api/v1/auth/login`)

## E12-S4 Non-functional checks

*As the researcher, I verify NFR2, NFR5, NFR7.*

- [ ] Extraction latency measured on the serving machine and recorded
- [x] Config test proves the LLM client is disabled when `APP_ENV=production`; network capture shows no outbound LLM calls
- [ ] Install and use on a real low-cost Android phone in Chrome; Lighthouse report saved

## Docs to update when this epic changes anything

- docs/DEPLOYMENT.md
- docs/DECISIONS.md
- docs/OPEN_QUESTIONS.md C1-C4
