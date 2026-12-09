---
trigger: glob
globs: "services/ml/pipelines/**, services/ml/notebooks/**, reports/**"
description: "Reproducibility and evaluation integrity rules for ML experiments."
---

# ML reproducibility and evaluation integrity

- Every experiment is a script `python -m pipelines.<x>`, seeded (forecasting 42; extraction 42, 43, 44; simulation draws 42) and deterministic where the library allows (LightGBM deterministic option).
- Every run writes `reports/runs/<run_id>.json`: settings, data date ranges, seeds, scores, git commit, library versions, data hash. Raw outputs are CSV: forecasts (item, origin, day), extraction (one row per test note), simulation (item, day), usability (participant).
- Splits are fixed by `docs/ML_PLAN.md`: Favorita train to 2017-04-15, validation 2017-04-16 to 2017-06-15, test 2017-06-16 to 2017-08-15; notes 70/15/15 by group. Never random-split time series. Never tune on test.
- The test period and test notes are used once, only by `pipelines.final_eval` (refuses a second run without `--force`, which is logged). Do not open test notes while developing.
- Metrics (MAE, RMSE, entity-level P/R/F1 via seqeval, fill rate, stockout rate, SUS) are fixed in thesis Table 3.13. Do not change or add measures after seeing results. Report unfavourable results.
- Gemini runs only on synthetic or consented/anonymised notes and only with `APP_ENV=experiment`. Log model version, date, tokens and latency. Ollama results are reported separately.
- Chapter 4 numbers come only from `make report` over saved CSVs, never typed by hand.
