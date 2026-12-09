---
name: run-evaluation
description: >-
  Runs the fixed thesis evaluations (forecast comparison, extraction comparison, restock
  simulation, functional tests, SUS analysis) and regenerates every Chapter 4 table and figure
  from saved CSVs. Use when asked to evaluate, compare models, run the simulation or produce
  results. Don't use to tune models (use train-model) or to change a metric.
---

# Run an evaluation

1. **Confirm what is being evaluated** against `docs/TESTING_AND_EVALUATION.md` section 3 (O1-O5) and thesis Table 3.13. The measures are fixed in advance; do not add, drop or redefine any.
2. **Preconditions**: the chosen settings and models exist from `train-model`; the git tree is clean; `contracts/restock_golden_cases.json` passes in both languages for restock work.
3. **Forecasting (O2)**: `python -m pipelines.final_eval --experiment forecast`. Refit on train+validation, rolling origin (14-day forecast every 7 days), closed days excluded. Outputs MAE and RMSE per model, by horizon band and family, Wilcoxon signed-rank on per-item MAE at 5%. The test period is used **once**; the script refuses a second run without `--force` (log the reason if you must).
4. **Extraction (O3)**: `python -m pipelines.final_eval --experiment extraction`. Same test notes for AfroXLMR (3 seeds, mean and spread) and Gemini (experiment mode only, synthetic or consented notes). seqeval entity-level exact match; overall, per entity, per language, per source; C1000 cost (Eq 3.7); median and p95 latency; record hardware.
5. **Restock (O4)**: `python -m pipelines.simulation.run --scenario base` then L=1, L=5, random lead time, sensitivity run, in that order of priority (the last ones are dropped first if time is short). Report fill rate, stockout rate, average stock, orders per item.
6. **Functional tests (O1)**: `make e2e` then `python -m pipelines.report tests` to fill `reports/tests/functional_results.csv` (expected, actual, pass or fail per TC).
7. **Usability (O5)**: `python -m pipelines.usability.sus reports/usability/participants.csv` (Eq 3.10, mean, 95% CI).
8. **Report**: `make report` rebuilds `reports/out/`. Every number in the thesis comes from these files. Commit run records and CSVs.
9. **Report honestly**, including results where the proposed method does not beat its baseline (thesis 3.9). Note limitations: Favorita transfer, censored demand, small and partly synthetic notes set.
