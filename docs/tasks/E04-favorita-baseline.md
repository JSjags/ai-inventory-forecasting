# E04 · Favorita data preparation and baseline

- **Track:** ML
- **Target:** Sprint 0 (9-13 Dec)
- **Traces to:** O2, FR7, TR10
- **Depends on:** E00 (ml skeleton only)

**Goal.** The 100-item Favorita subset, the time split, the evaluation harness and the seasonal naive baseline are reproducible from one command.

> Do not touch the test period except via the guarded final evaluation.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E04-S1 Data access

*As the researcher, I want the raw Favorita files in a known place, so that every run starts from the same data.*

- [ ] `make fetch-data` downloads via Kaggle CLI into `services/ml/data/raw/` (needs D2: token and rules accepted); checksums recorded in `data/MANIFEST.json` *(code & offline manifest test ready; awaiting Jesse's Kaggle run)*
- [x] Raw and processed data are gitignored; README in `data/` explains how to recreate them

## E04-S2 Subset and cleaning

*As the researcher, I want the exact subset of thesis 3.5.1-3.5.2, so that results are defensible.*

- [x] `python -m pipelines.forecasting.make_subset` selects the median store, six families, 2015-01-01..2017-08-15, items with sales on at least 80% of days, top 100 by units
- [x] Missing dates zero-filled; negatives set to 0; promotion NaN = 0; closed days (zero store transactions) flagged; four-week post-earthquake flag from 2016-04-16; pay-day flag
- [ ] Output Parquet `data/processed/favorita_100.parquet` plus `subset_report.json` (store id, item ids, row counts, % zero days) *(generator implemented; awaiting real Favorita run)*
- [x] Unit tests on a tiny synthetic frame cover each cleaning rule

## E04-S3 Split and baseline

*As the researcher, I want the thesis split and rolling-origin harness, so that all models are compared identically.*

- [x] Split exactly per Table 3.9 (train to 2017-04-15, validation 61 days, test 61 days); test accessible only through `final_eval` guard
- [x] Rolling origin: new 14-day forecast every 7 days, last origin leaves all 14 days inside the period; closed days excluded from errors
- [x] `metrics.py` implements MAE and RMSE (Eq 2.4, 2.5) with tests against hand-computed values
- [ ] Seasonal naive (Eq 2.6, m=7) produces validation MAE and RMSE; run record JSON written to `reports/runs/` with seed, date ranges, git commit *(script & synthetic test ready; awaiting real Favorita run)*
- [x] Feature builder test proves no feature reads data after the forecast origin (leakage test)

## Docs to update when this epic changes anything

- docs/ML_PLAN.md (actual store id, item list, counts)
- docs/THESIS_MAPPING.md if file paths changed
