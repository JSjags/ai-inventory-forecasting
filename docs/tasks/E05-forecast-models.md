# E05 · Prophet and LightGBM

- **Track:** ML
- **Target:** Sprints 1-3 (14 Dec - 3 Jan)
- **Traces to:** O2, FR7
- **Depends on:** E04

**Goal.** Tune and compare the three models, pick the deployed one by the thesis rule, and package it.

> First thing dropped if time runs short: none; this is Objective 2. Smaller grids are the allowed fallback.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E05-S1 LightGBM global model

*As the researcher, I want the 72-setting grid on validation, so that the model choice is principled.*

- [x] Feature builder per thesis 3.5.4 (lags 1/7/14/28; rolling mean+std 7/14/28; calendar; promotion; holiday; item; horizon 1..14)
- [x] Grid: leaves {15,31,63} x lr {0.03,0.05,0.1} x min rows {20,50} x feature fraction {0.8,1.0} x loss {regression, tweedie}; up to 2,000 trees, early stopping 100 rounds on validation MAE; deterministic on; seed 42 (A9)
- [x] Best setting by validation MAE, RMSE for ties; saved with `save_model` (val MAE `14.2563`, RMSE `25.2781`; `tweedie`, `num_leaves=15`, `lr=0.03`, `min_child_samples=20`, `feature_fraction=0.8`, `best_iteration=1682`)

## E05-S2 Prophet per item

*As the researcher, I want per-item Prophet with the 12-setting grid, so that the second candidate is fair.*

- [x] Weekly and yearly seasonality; Ecuadorian holidays from `holidays_events`; promotion regressor; negatives clipped to 0
- [x] Grid changepoint_prior_scale {0.01,0.05,0.1,0.5} x seasonality_prior_scale {1,5,10}; parallel over items; smaller grid fallback documented if too slow
- [x] Saved with `model_to_json` per item (100 per-item models; val MAE `15.0906`, RMSE `26.9520`)

## E05-S3 Selection and test evaluation (once)

*As the researcher, I want one final comparison on the test period, so that Objective 2 can be answered.*

- [x] Refit chosen settings on train+validation; evaluate once on test via rolling origin through the guarded `final_eval` (`reports/forecast/final_test_results.json`)
- [x] Tables: MAE and RMSE per model; by horizon band (1-7, 8-14); by product family; Wilcoxon signed-rank on per-item MAE at 5% (`p = 5.82e-17` for LightGBM vs seasonal naive)
- [x] Deployed model = lowest test MAE among models beating the baseline on **both** MAE and RMSE (`lightgbm`: test MAE `14.8419` [-25.0%], RMSE `31.7400` [-25.7%] vs seasonal naive `19.7855` / `42.7331`)
- [x] Release folder `models/forecast/v1/` with `manifest.json` (version `lightgbm-v1`, date ranges, scores, library versions, git commit)

## Docs to update when this epic changes anything

- docs/ML_PLAN.md results section
- docs/THESIS_MAPPING.md
