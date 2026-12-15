# `services/ml/data/`

Per **ADR-014**, raw datasets, processed subsets, and participant note corpora are **gitignored** (Kaggle licence terms, file size, and trader privacy). Only this README, `.gitkeep` placeholders, and approved note-collection governance files are committed.

Paths are controlled by the `DATA_DIR` environment variable (default: `services/ml/data`).

---

## 1. `raw/` — Corporación Favorita raw CSVs (E04-S1)

Expected files from Kaggle competition `favorita-grocery-sales-forecasting`:
- `train.csv` (~125M rows, 2013-01-01..2017-08-15)
- `stores.csv`
- `items.csv`
- `transactions.csv`
- `oil.csv`
- `holidays_events.csv`
- `MANIFEST.json` (generated automatically with SHA-256 checksums)

### How to recreate `raw/`

1. Accept the competition rules on Kaggle for **Favorita Grocery Sales Forecasting** (`OPEN_QUESTIONS.md` item D2).
2. Provide Kaggle credentials in **either** way:
   - Export `KAGGLE_USERNAME` and `KAGGLE_KEY` (e.g. in `.env`), **or**
   - Save your API token at `~/.kaggle/kaggle.json` (`chmod 600 ~/.kaggle/kaggle.json`).
3. Install the optional `data` dependency group and download:
   ```bash
   cd services/ml
   uv sync --extra dev --extra data
   .venv/bin/python -m pipelines.forecasting.fetch_data
   ```
   If you downloaded and extracted the CSVs manually into `services/ml/data/raw/`, generate `MANIFEST.json` without hitting the network:
   ```bash
   cd services/ml
   .venv/bin/python -m pipelines.forecasting.fetch_data --manifest-only
   ```

---

## 2. `processed/` — Cleaned 100-item Favorita subset (E04-S2 & E04-S3)

Generated outputs (gitignored):
- `favorita_100.parquet` (or `favorita_100.csv` when using `--csv-fallback`)
- `subset_report.json` (`store_id`, `item_ids`, `row_count`, `closed_day_count`, `pct_zero_days`)

### How to recreate `processed/` and run the seasonal naive baseline

1. Install the optional `forecast` dependency group (includes `pyarrow` for Parquet):
   ```bash
   cd services/ml
   uv sync --extra dev --extra forecast
   ```
2. Build the thesis 3.5.1–3.5.2 subset (median store, 6 retail families, `2015-01-01`..`2017-08-15`, ≥80% active days, top 100 items, zero-fill, returns clipped to 0, closed-day / earthquake / pay-day flags):
   ```bash
   cd services/ml
   .venv/bin/python -m pipelines.forecasting.make_subset
   ```
   *(If running with base dependencies only, add `--csv-fallback` to write `favorita_100.csv`.)*
3. Run the Table 3.9 validation seasonal naive baseline (`m = 7`, Eq. 2.6, seeded with `GLOBAL_SEED=42`):
   ```bash
   cd services/ml
   .venv/bin/python -m pipelines.forecasting.baseline
   ```
   This writes a deterministic TR10 run record to `reports/runs/` and raw predictions to `reports/forecast/`.

> **Evaluation integrity:** Never access the Table 3.9 test period (`2017-06-16`..`2017-08-15`) during development. `pipelines.forecasting.splits` enforces `TestSplitGuardError` unless explicitly invoked by `pipelines.final_eval`.

---

## 3. `notes/` — English/Pidgin transaction notes corpus (E06)

- **Committed governance files** (kept in git):
  - `CONSENT_FORM.md`
  - `INFORMATION_SHEET.md`
  - `ANNOTATION_GUIDELINES.md`, `label_studio_config.xml`, `MANIFEST.json` (added in E06)
- **Gitignored data files** (never committed for privacy):
  - Synthetic notes, consented/anonymised trader notes, and BIO gold JSONL splits (`train`/`val`/`test`).

### How to recreate `notes/`

Run the E06 notes dataset pipeline (`services/ml/pipelines/notes/`, scheduled in Epic E06) to regenerate the synthetic corpus and merge any locally stored, anonymised, consented trader notes before labelling in Label Studio.
