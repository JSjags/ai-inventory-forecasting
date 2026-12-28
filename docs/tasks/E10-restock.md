# E10 · Restock module and simulation

- **Track:** Platform + ML
- **Target:** Sprints 2-4 (21 Dec - 10 Jan)
- **Traces to:** FR8, FR10, O4, TR8, TR11, TR12
- **Depends on:** E03, E09 (naive forecast is enough to start); E05 selection for the simulation

**Goal.** Recommendations exactly as the thesis defines them, proven by golden vectors, evaluated against the naive rule.

> Hardest thing to get wrong: the asymmetric rounding. Read RESTOCK_LOGIC.md section 2 before coding.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E10-S1 Go restock package

*As the system, I compute DL, SS, ROP, I and Q the way the thesis does.*

- [x] `internal/restock` implements the six steps of 3.6.3; rounding rules per RESTOCK_LOGIC.md section 2 (SS ceil for ROP, raw buffer in Q, ceil to purchase units)
- [x] Test loads `contracts/restock_golden_cases.json` and reproduces every `expected` field for all four cases (Peak milk 4 cartons ₦120,000; noodles 17 cartons ₦204,000)
- [x] Edge cases from RESTOCK_LOGIC.md section 4 each have a test: zero-sales, slow-moving (28 days), unit conversion, limited history flag (under 14 days), no figure and no sales

## E10-S2 Lead-time learning and recommendation lifecycle

*As a trader, I want advice that learns my supplier's real lead time and lets me act on it.*

- [ ] `PATCH /recommendations/{id}` supports ordered (stores `ordered_on`), received (stores `received_on`, `actual_lead_days` generated), dismissed (FR10)
- [ ] After three actual lead times, L = ceil(max(entered, mean of last 3)) (TR8)
- [ ] One pending and one ordered row per product; on-order quantity counts toward stock position
- [ ] Recommendation runs nightly and after each confirmed sale (TR12); the message 'Buy 4 cartons of Peak milk (about ₦120,000)' is built server-side

## E10-S3 Python simulator

*As the researcher, I simulate both policies on identical demand.*

- [ ] `pipelines/simulation`: 100 items, 61-day test period, start stock = 14 days of average validation sales, arrivals then demand then order, unmet demand lost, whole units
- [ ] Naive rule Eq 3.3 (`S7`) and the module use the same demand and lead times; module uses the chosen model's fresh daily forecast
- [ ] Python restock policy passes the same golden vectors as Go
- [ ] Outputs: `reports/simulation/log.csv`; fill rate (3.8), stockout rate (3.9), average stock, orders per item

## E10-S4 Scenarios (drop in this order if time is short)

*As the researcher, I check robustness.*

- [ ] Base case L=2, R=7, z=1.65 (mandatory)
- [ ] Repeat with L=1 and L=5 (first to drop after the base case)
- [ ] Random actual lead time from {1,2,3} with a fixed seed while the module plans with L=2
- [ ] Censored-demand sensitivity run (A12); ranking of policies compared with and without the adjustment (dropped first)

## Docs to update when this epic changes anything

- docs/RESTOCK_LOGIC.md
- docs/ML_PLAN.md
- docs/THESIS_MAPPING.md
