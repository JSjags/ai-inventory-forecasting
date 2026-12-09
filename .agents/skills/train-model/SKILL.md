---
name: train-model
description: >-
  Trains or tunes a forecasting model (seasonal naive, Prophet, LightGBM) or the AfroXLMR
  extraction model reproducibly with seeds, run records and versioned model folders. Use when
  asked to train, tune, retrain or package a model. Don't use for the final test-set
  comparison or report tables (use run-evaluation) or for serving code changes.
---

# Train a model (reproducibly)

1. **Identify the experiment** in `docs/ML_PLAN.md` (X1 forecasting, X2 extraction) and the epic story (E04, E05, E07). Read the exact grid, features and splits there. Do not invent hyperparameters outside the thesis grids.
2. **Data**: check `services/ml/data/` has the processed data or notes gold set and its `MANIFEST.json` hash. If not, run the data-prep story first. The **test period and test notes are off limits** here; train and validate only.
3. **Run as a script**: `python -m pipelines.forecasting.train_lightgbm`, `train_prophet`, or `python -m pipelines.extraction.train --seed 42`. Never hand-run notebook cells as the source of truth; notebooks only call scripts.
4. **Seeds**: forecasting 42 (Python, NumPy, LightGBM, deterministic on); extraction seeds 42, 43, 44 after the learning rate is chosen on validation. Values come from `contracts/assumptions.yaml` via config.
5. **Selection**: lowest validation MAE (RMSE breaks ties) for forecasting; best validation F1 checkpoint for extraction (early stop after 3 epochs without improvement). Use the free Colab or Kaggle GPU for AfroXLMR; checkpoint so sessions can resume.
6. **Run record**: write `reports/runs/<run_id>.json` with settings, date ranges, seeds, validation scores, git commit, library versions, data hash.
7. **Package** a release folder `services/ml/models/<forecast|extract>/vN/` with weights, tokenizer or feature list, labels, and `manifest.json`. Keep the previous version for rollback. Binaries are not committed; publish them as a release asset or Kaggle dataset and note the URL in the manifest.
8. **Unit tests** for any new code (metrics, feature leakage, label alignment of first sub-words). `make ml-test`.
9. Report validation numbers only. Hand over to `run-evaluation` for the one-time test evaluation. Update `docs/ML_PLAN.md` with chosen settings.
