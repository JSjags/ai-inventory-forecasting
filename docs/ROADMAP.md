# ROADMAP

Written **Wednesday 9 December 2026**; **re-baselined Tuesday 15 December 2026** (see `docs/sprints/2026-12-15-kickoff.md`). Source plan: thesis 3.2.3 (Table 3.1) and 3.2.4 (Table 3.2). Hard dates: **Chapter Four due Monday 11 January 2027**; project cycle ends **Friday 26 March 2027** (Miva cycle, given by Jesse; not in the thesis, which says only "February 2027" for the project deadline).

## 1. Reality check (read first)

The thesis planned five one-week sprints from 23 November plus a buffer week (21-27 Dec) and a final week (4-10 Jan). Nothing was built by Sprint 0's original close (13 Dec), so as of **15 December 2026** we are starting 2-3 days behind the 9 Dec plan. **Roughly five sprints of work must fit into the 26 days between 15 December and 10 January** (19 days to the 3 Jan prototype freeze).

This re-baselined plan therefore:

1. Runs **four parallel lanes** (Platform, Web, ML, Data/people — strictly one agent per directory) so Antigravity agents work on independent epics at once.
2. Keeps the thesis's own **scope-control order**: MVP first; drop censored-demand sensitivity run, extra simulation scenarios, full E05 tuning grids, cloud hosting polish (Tier-0 laptop Compose fallback), and PWA visual polish, in that order, if time runs short.
3. Starts the **long-lead human items today (15 Dec)** (supervisor approval of study design and consent form; second annotator; Kaggle Favorita download; trader recruitment), because they cannot be sped up by agents.
4. Keeps **Fri 25 December** off, and opens **Sat 26-Sun 27 December** as an active catch-up and GPU-training buffer for carried-over work.
5. Defines **go/no-go gates** with pre-agreed fallbacks, all taken from thesis 3.2.4.

Capacity assumption (confirm in OPEN_QUESTIONS E1): about 5-6 productive hours per weekday and 3-4 on weekends, with agents doing most first drafts and Jesse reviewing, running training notebooks, and doing the human work.

```mermaid
gantt
    title Build plan (re-baselined 15 Dec 2026 to 26 Mar 2027)
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Platform
    E00 E01 repo, compose, schema          :p1, 2026-12-15, 2d
    E02 E03 auth, products, stock ledger   :p2, 2026-12-17, 4d
    E08 notes API and confirm              :p3, 2026-12-19, 7d
    E09 forecast service and scheduler     :p4, 2026-12-23, 8d
    E10 restock module                     :p5, 2026-12-21, 5d
    E11 PWA screens and offline outbox     :p6, 2026-12-17, 17d
    E12 integration, tests, deploy         :p7, 2026-12-28, 7d
    section ML
    E04 Favorita subset and baseline       :m1, 2026-12-15, 2d
    E05 Prophet and LightGBM               :m2, 2026-12-17, 6d
    E07 AfroXLMR and LLM comparison        :m3, 2026-12-21, 13d
    E10 simulation                         :m4, 2026-12-28, 6d
    Final experiment runs                  :m5, 2026-12-30, 4d
    section Data and people
    Supervisor approval and consent form   :h1, 2026-12-15, 5d
    E06 notes dataset and labelling        :h2, 2026-12-15, 12d
    Recruit traders                        :h3, 2026-12-18, 16d
    E13 SUS sessions                       :h4, 2027-01-04, 5d
    section Write-up
    E14 Chapter 4 draft                    :w1, 2027-01-04, 7d
    Chapter 4 due                          :milestone, 2027-01-11, 0d
    E14 Chapter 5 and final write-up       :w2, 2027-01-12, 47d
    Defence preparation                    :w3, 2027-03-01, 25d
    Cycle ends                             :milestone, 2027-03-26, 0d
```

## 2. Week-by-week sprints to the build deadline

Weeks run Monday to Sunday, except the compressed Sprint 0+1 which starts Tuesday 15 Dec.

### Sprint 0+1 (Compressed): Tue 15 - Sun 20 Dec, "Foundation, auth/stock and first models"

| Track | Work (epics) |
|---|---|
| Platform | **Days 1-2 (15-16 Dec, Mini-Gate M1):** **E00** repo, Compose (Colima on external volume), Makefile, CI, contract tooling. **E01** schema, goose migrations, `db-check`, `sqlc`. **Days 3-6 (17-20 Dec):** **E02** auth + shop settings, **E03** products, stock ledger, adjustments; start **E08** notes API against mock `/extract`. |
| Web | Start **E11** right after `E00-S4` (`make gen-api-types`): app shell, Serwist Turbopack setup, login/register, product screens, IndexedDB outbox skeleton. |
| ML | **Days 1-2:** **E04** Favorita download (`fetch-data`), subset, cleaning, split, seasonal naive baseline on validation. **Days 3-6:** **E05** Prophet and LightGBM tuning on validation; comparison table; Wilcoxon script. |
| Data/people | **Day 1 (15 Dec):** **E06-S1** information sheet (with Pidgin script), consent form, anonymisation SOP drafted and **sent to Dr. Atanda today** (thesis 3.9: approval before any participant is contacted). **Days 2-6:** **E06-S2/S3** guidelines, Label Studio XML, synthetic generator, collection form, pilot 30 notes double-labelled once second annotator (`A3`) is confirmed. |
| Thesis | Confirm open assumptions (`OPEN_QUESTIONS` section A) in a 30-minute pass. |

**Mini-Gate M1 (Wed 16 Dec) acceptance:** `make up` starts db, api, ml, web healthy; `ml` unreachable from host; migrations apply and `make db-check` passes; `make check` green; `make gen-api-types` and `make spec-diff` pass; E04 baseline run record saved (once Favorita downloaded); ethics pack sent to supervisor.

**Milestone M2 (Sun 20 Dec) acceptance:** model comparison on validation reproducible from `E05`; Go unit/integration tests for auth and products pass (TC11, TC12); login and product screens work against the API; pilot kappa computed; supervisor approval received or chased.

### Sprint 2: Mon 21 - Sun 27 Dec, "Notes end to end, restock logic" (Fri 25 Dec off; Sat 26-Sun 27 Dec active carry-over / GPU buffer)

| Track | Work |
|---|---|
| Platform | **E08** confirm flow with the real stock transaction. **E10** restock module in Go and golden-vector tests. **E11** note entry and confirmation screens, offline queue. **E09** seasonal-naive fallback in Go and `/forecast` stub. |
| ML | **E07** fine-tune AfroXLMR (Colab/Kaggle), Gemini set-up with structured output, `/extract` real implementation. |
| Data/people | **E06** labelling finished; kappa on the 20% sample; splits frozen. |

**Milestone M3 (Sun 27 Dec) acceptance:** a note goes from entry to confirmed stock update on a phone-sized browser (TC1, TC2, TC6, TC7); restock calculation reproduces the Peak milk and noodles golden cases in Go; AfroXLMR has validation F1 for at least one seed; `/extract` returns spans. Frozen note splits.

### Sprint 3: Mon 28 Dec - Sun 3 Jan, "Integration and prototype freeze"

| Track | Work |
|---|---|
| Platform | **E09** nightly scheduler plus internal trigger endpoint; cold-start rules. **E11** dashboard and recommendation actions (FR9, FR10). **E12** integration, functional test suite TC1-TC13, deployment or Compose demo, seed demo shop, NFR2 latency check. |
| ML | **E07** full extraction comparison: 3 seeds, test set once, Gemini run, cost and latency. **E04/E05** final test-period evaluation (once). **E10** restock simulation base case. |
| Data/people | Trader sessions scheduled; SUS sheet and task script printed; demo data ready. |

**Milestone M4 (Sun 3 Jan) acceptance, = thesis Sprint 5 "complete prototype ready for the usability sessions":** all MVP features work on the demo environment; TC1-TC13 executed with results recorded; final forecasting and extraction test results exist as run records; simulation base case done; sessions booked.

### Sprint 4: Mon 4 - Sun 10 Jan, "Sessions, results, Chapter 4"

| Track | Work |
|---|---|
| Platform | **Fixes for problems found in sessions only.** No new features. |
| ML | Simulation scenarios L = 1, L = 5, random lead time (if time allows; first thing dropped); `make report` regenerates every table and figure. |
| Data/people | **E13** SUS sessions with 5 to 10 traders (four tasks, SUS questionnaire, task times), analysis with 95% CI. |
| Thesis | **E14** Chapter 4 draft from `docs/THESIS_MAPPING.md` and generated reports. |

**Milestone M5 (Sun 10 Jan) acceptance:** every Chapter 4 table/figure exists and was produced by scripts from saved CSVs; Chapter 4 draft complete; Jesse's review pass done.

## 3. After the build

| Date | Milestone | Acceptance |
|---|---|---|
| **Mon 11 Jan 2027** | **M6: Chapter Four due** | submitted |
| 12 Jan - 28 Feb | **M7: Chapter Five and full write-up** | conclusions, limitations (Favorita transfer, censored demand, small notes set), future work (Yoruba, Hausa, Igbo, voice, WhatsApp); final submission date per Miva (the thesis says February 2027, confirm) |
| 12 Jan - 14 Feb | Optional stretch, only if every MVP and Chapter 4 item is done | E15: RAG question-and-answer, live dashboard updates; never evaluated (thesis 1.5) |
| 1 - 25 Mar | **M8: Defence preparation** | slides and Q&A guide updated with real results; demo rehearsed on Compose |
| **Fri 26 Mar 2027** | **Cycle ends** | |

## 4. Gates and fallbacks (all from thesis 3.2.4 unless noted)

| Gate | Check | If it fails |
|---|---|---|
| **G1, Wed 16 Dec (re-baselined from 13 Dec)** | M1 met | Cut CI polish; carry the web shell to Thu 17 Dec; do not start new epics. |
| **G2, Sun 20 Dec** | M2 met, supervisor approval received | If approval is late, collect **only synthetic** notes for now and keep recruiting for after approval; increase synthetic share and report it. |
| **G3, Sun 27 Dec** | M3 met, AfroXLMR trained | PWA and API stay on the `/extract` contract; manual entry form used in demos; report best model reached. Drop the sensitivity run and extra simulation scenarios. |
| **G4, Sun 3 Jan** | M4 met | Run SUS sessions from Docker Compose on a laptop (thesis fallback); drop PWA polish; scenario runs L = 1/5 and random lead time are cancelled. |
| **G5, Sun 10 Jan** | M5 met | Submit Chapter 4 with what exists, state limits honestly; ask supervisor in advance whether SUS sessions may finish after 11 Jan (OPEN_QUESTIONS E2). |

## 5. Critical path

`Favorita subset → baseline → Prophet/LightGBM → final test eval` (ML track, gates Objective 2 and the restock simulation).
`Guidelines → approval → collection → labelling → fine-tune → comparison` (data track, the longest; gates Objective 3).
`Schema → auth/products → notes + stock → restock → dashboard → deploy → sessions` (platform track; gates Objective 5).

The restock simulation (O4) needs the chosen forecasting model, so E10-simulation starts only after E05 selection. The nightly job needs the `/forecast` contract but not the final model.

## 6. How to use Antigravity agents on this plan

- One epic file in `docs/tasks/` = one agent task. Tell the agent: "Do the first unchecked story in `docs/tasks/E0X-*.md` following AGENTS.md."
- Run independent epics in parallel (platform, ML, tests/docs). Do **not** run two agents on the same service directory at once.
- Before merging an agent's work: `make check` must pass, the epic checklist must be ticked, and docs listed in the epic's "Docs to update" must be edited (rule `docs-update`).
- Kick off each sprint with the `sprint-kickoff` skill (`/sprint-kickoff`) and close it with a short review note in `docs/sprints/YYYY-MM-DD-review.md` (thesis 3.2.2: a short review at the end of each sprint).
