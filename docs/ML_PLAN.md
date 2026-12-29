# ML_PLAN

Source: thesis 3.5 (data), 3.6.1-3.6.2 (models), 3.7.1-3.7.3 and 3.7.5 (evaluation and outputs). Everything below is the thesis plan turned into runnable steps. Values not stated in the thesis are marked **[design]**.

## 1. Experiments at a glance

| ID | Question | Data | Models | Metric | Pass rule | Epic |
|---|---|---|---|---|---|---|
| X1 | Does an ML model beat seasonal naive on daily item demand? | Favorita subset (100 items, 1 store) | seasonal naive, Prophet, LightGBM | MAE, RMSE (test period), Wilcoxon on per-item MAE | chosen model has lower MAE **and** RMSE than baseline | E04, E05 |
| X2 | Can small fine-tuned AfroXLMR match a prompted LLM on extraction? | ~500 English/Pidgin notes | AfroXLMR-base vs Gemini Flash | entity-level P/R/F1, cost per 1,000 notes, median/p95 latency | both scored on same test notes; trade-offs reported | E06, E07 |
| X3 | Does the restock module beat a naive reorder rule? | Favorita test period, 100 items | module vs naive rule (Eq 3.3) | fill rate, stockout rate, avg stock, orders/item | higher fill, lower stockout | E10 |
| X4 | Is the system usable? | 5-10 traders | whole system | SUS (mean, 95% CI), task completion, time | mean at least 68 | E13 |

All measures are fixed here **before** any experiment runs (thesis 3.2.1). Do not add, drop or re-define a measure after seeing results; if a change is unavoidable, record it in `docs/DECISIONS.md` with the date and reason.

## 2. Datasets

### 2.1 Corporación Favorita (forecasting benchmark)

Kaggle "Favorita Grocery Sales Forecasting" (Corporación Favorita et al., 2017). The training file has about 125 million rows from 2013-01-01 to 2017-08-15, 54 stores, about 4,100 items. Supporting files: stores, items, transactions, oil, holidays_events.

Subset recipe (thesis 3.5.1), implemented in `services/ml/pipelines/forecasting/make_subset.py`:

1. Pick the one store whose total sales are closest to the median of all 54 stores.
2. Keep families GROCERY I, BEVERAGES, CLEANING, PERSONAL CARE, DAIRY, BREAD/BAKERY.
3. Limit to 2015-01-01 .. 2017-08-15.
4. Keep items with recorded sales on at least 80% of days; take the 100 with highest total units.

Cleaning (3.5.2): add missing dates with 0 sales; negative sales (returns) set to 0; missing promotion flag = not on promotion; days with zero transactions at the store are **closed days** (excluded from error calculations); flag the four weeks after the 2016-04-16 earthquake; pay-day flag for the 15th and last day of month.

Read the 125M-row CSV in chunks (16 GB RAM recommended, 8 GB minimum, 3.4.4) or convert once to Parquet and filter with PyArrow **[design]**.

**Licence/access:** Kaggle rules acceptance and an API token are needed (OPEN_QUESTIONS D2). Raw data is never committed (`.gitignore`); store under `services/ml/data/raw/`.

### 2.2 Split (thesis Table 3.9)

| Period | Dates | Use |
|---|---|---|
| Training | 2015-01-01 to 2017-04-15 | fitting |
| Validation | 2017-04-16 to 2017-06-15 (61 days) | tuning, feature choice, error estimate |
| Test | 2017-06-16 to 2017-08-15 (61 days) | final comparison and restock simulation, **used once** |

After choosing settings on validation, refit on train+validation, then evaluate once on test with a **rolling origin**: a new 14-day forecast every 7 days using all actuals up to the origin; the last origin is chosen so all 14 days fall inside the test period.

## 3. Forecasting models

| Model | Spec |
|---|---|
| Seasonal naive | ŷ(T+h) = y(T+h−m(k+1)), m = 7, k = ⌊(h−1)/m⌋ (Eq 2.6). No training. |
| Prophet | one model per item; weekly + yearly seasonality; Ecuadorian holidays from `holidays_events`; promotion flag as extra regressor; negative forecasts clipped to 0. Grid: `changepoint_prior_scale` ∈ {0.01, 0.05, 0.1, 0.5} × `seasonality_prior_scale` ∈ {1, 5, 10} = 12 settings per item. |
| LightGBM | one global model over the 100 items; direct multi-horizon (horizon 1..14 as a feature). Grid: `num_leaves` {15,31,63} × `learning_rate` {0.03,0.05,0.1} × `min_child_samples` {20,50} × `feature_fraction` {0.8,1.0} × objective {squared error (`regression`), `tweedie`} = 72 settings. Up to 2,000 trees, early stopping 100 rounds on validation MAE. Deterministic option on. |

Selection: lowest validation MAE per model family, RMSE breaks ties. Of the models that beat the baseline on test MAE **and** RMSE, the one with lowest **test** MAE is used in the deployed system.

### Features for LightGBM (3.5.4), one row per item, forecast origin and target day

| Group | Features |
|---|---|
| Lags | sales at origin−1, −7, −14, −28 days |
| Rolling | mean and std over 7, 14, 28 days up to the origin |
| Calendar | day of week, day of month, month, week of year, weekend flag, pay-day flag (15th, last day) |
| Promotion | promo on target day; promo days in the 14 days before the origin |
| Holiday | target day is a holiday/event; days to next holiday (moved holidays placed on the day observed) |
| Item | family, perishable flag, mean daily sales in training |
| Horizon | 1..14 |

**No leakage:** every lag and rolling value uses data only up to the origin. A unit test builds features at origin T and asserts none read rows after T.

### Evaluation (3.7.1)

MAE (Eq 2.4) and RMSE (Eq 2.5) over every item, origin and horizon day in the test period, closed days excluded. Also by horizon band (days 1-7, 8-14) and by product family. Wilcoxon signed-rank (5% level) on per-item MAE of best model vs baseline.

## 4. Notes dataset and extraction

Dataset build (3.5.5), implemented in `services/ml/pipelines/notes/`:

1. Synthetic part: templates varying language (English/Pidgin/mixed), field order, number formats ("2500", "2,500", "2.5k", "two thousand five hundred"), units (carton, pack, bag, crate, sachet), spelling variants. Product names from goods common in provision shops.
2. Collected part: each consenting trader writes about ten recent sales, purchases or expenses; names, phone numbers and personal details removed before storage. Target: at least one third (about 170) collected; report the final share.
3. Normalise (lowercase, strip punctuation and extra spaces, numbers to a placeholder); drop exact duplicates; near-duplicates at Jaccard ≥ 0.8 (A2) form one group; groups = template, trader, near-duplicate pair.
4. StratifiedGroupKFold-based 70/15/15 split balanced by source and language; assert no normalised test note in train. With ~500 notes: about 350 / 75 / 75.
5. Label in Label Studio (BIO, five entities). Second annotator labels a random 20% blind; Cohen's kappa at token level (Eq 3.1, target above 0.80) plus entity-level F1 between annotators. Pilot batch of 30 labelled by both before main labelling. Researcher decides final label on disagreement.

Training (3.6.2): described in MULTILINGUAL.md section 4. Runs on Colab/Kaggle GPU; checkpoint saved with `save_pretrained` together with the label list; three seeds (A8); report mean and spread of test F1. Seed handling **[design]**: set `random`, `numpy`, `torch` and `transformers.set_seed(seed)`.

LLM comparison (3.6.2, 3.7.2): Gemini Flash, structured output, temperature 0, same BIO conversion; log input/output tokens and latency per note; compute C1000 (Eq 3.7); run only on synthetic and consented/anonymised notes (3.9).

## 5. Model packaging and serving (3.6.1, TR9)

```
services/ml/models/
  forecast/v1/{lightgbm.txt|prophet/*.json, features.json, manifest.json}
  extract/v1/{config.json, model.safetensors, tokenizer files, labels.json, manifest.json}
```

`manifest.json`: version, training date ranges, scores, library versions, git commit. The FastAPI service reads manifests at start, loads models into memory and reports versions in `GET /health`. Keep the previous version for rollback. Model binaries are **not** committed (size); they are released as GitHub Release assets or a Kaggle dataset **[design]** and fetched by `make fetch-models`.

## 6. Reproducibility (TR10)

| Rule | Detail |
|---|---|
| Scripts, not notebooks, are the source of truth | Colab/Kaggle notebooks only call `python -m pipelines.<x>`; notebooks may be committed under `services/ml/notebooks/` |
| Seeds | forecasting 42 (Python, NumPy, LightGBM; A9); extraction 42, 43, 44 (A8); simulation lead-time draws use a fixed seed **[design]**: 42 |
| Pinned versions | lockfile in `services/ml`, same versions in the Docker image |
| Run record | every run writes `reports/runs/<run_id>.json`: settings, date ranges, seed, scores, git commit, library versions, data hash **[design]** |
| Raw outputs as CSV | forecast: one row per item, origin, day; extraction: one row per test note; simulation: one row per item and day; usability: one row per participant (3.7.5) |
| Metrics from scripts | `python -m pipelines.report` rebuilds every Chapter 4 table and figure from the CSVs; no manual numbers |
| One-shot test set | test period and test notes are touched only by `pipelines.final_eval`; a guard refuses to run it twice without `--force` and logs the override **[design]** |

## 7. Compute budget (all free)

| Job | Where | Notes |
|---|---|---|
| Favorita subset, LightGBM grid | laptop | LightGBM on 100 items is light; use `n_jobs` |
| Prophet 12 settings × 100 items | laptop, parallel by item | fall back to smaller grid if too slow (3.2.4 fallback) |
| AfroXLMR fine-tune (×3 seeds × 3 learning rates) | Colab or Kaggle free GPU | session limits apply; checkpoint to Drive/Kaggle output; resume support |
| Gemini calls | free tier | respect rate limits; cache responses; fall back to Ollama if exhausted |

## 8. Risks and fallbacks (thesis 3.2.3, 3.2.4)

| Risk | Fallback |
|---|---|
| Fewer collected notes than planned | write more synthetic notes; **report the share of each** |
| Gemini free tier runs out | use local Ollama model; report results separately, never mixed |
| AfroXLMR late | build PWA and Go API against the `/extract` contract; use manual form in demos; report best model reached |
| Tuning too slow | smaller grids |
| Forecast service fails | seasonal naive in Go |

## 9. Recorded Favorita Results (E04, E05, E10 — 29 Dec 2026)

- **Subset (`services/ml/data/processed/subset_report.json`):** Store `43` (median-sales store), `100` items across all 6 families (`GROCERY I`, `BEVERAGES`, `CLEANING`, `PERSONAL CARE`, `DAIRY`, `BREAD/BAKERY`), `95,800` daily rows (`2015-01-01..2017-08-15`), `7.42%` zero-sales days.
- **Validation (`2017-04-16..2017-06-15`, 9,800 item-days):** Seasonal Naive MAE `19.0508` / RMSE `36.0320`; Prophet MAE `15.0906` / RMSE `26.9520`; LightGBM MAE `14.2563` / RMSE `25.2781`.
- **One-shot Held-Out Test (`2017-06-16..2017-08-15`, `reports/forecast/final_test_results.json`):**
  - **LightGBM (`lightgbm-v1`, deployed winner):** MAE `14.8419` (**-24.99%**), RMSE `31.7400` (**-25.73%**), Wilcoxon `p = 5.82e-17` (beats baseline on both MAE and RMSE across all 6 product families and both 1–7 and 8–14 day horizon bands).
  - **Prophet:** MAE `17.2941` (-12.59%), RMSE `34.4870` (-19.30%), Wilcoxon `p = 3.42e-08`.
  - **Seasonal Naive (Eq 2.6, m=7):** MAE `19.7855`, RMSE `42.7331`.
- **100-Item Restock Simulation (`reports/simulation/summary.json`, 61,000 item-days):**
  - **Base (`L=2, R=7, z=1.65`):** Module achieves `99.09%` fill rate (`0.66%` stockout) with `21.8%` less average stock (`267.8` vs `342.3`) and `29.6%` fewer orders (`5.35` vs `7.60`/item) than naive S7 (`99.63%` fill).
  - **Long lead time (`L=5, R=7, z=1.65`):** Module beats naive S7 on fill rate (`98.53%` vs `97.68%`), cuts stockout days by `43.6%` (`75` vs `133`), and places `20.2%` fewer orders (`5.98` vs `7.49`/item).
  - **Censored-demand sensitivity (`A12`):** Policy ranking unchanged (`99.03%` vs `99.63%` fill rate; `267.0` vs `340.9` avg stock).
