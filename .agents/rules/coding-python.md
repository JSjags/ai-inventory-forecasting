---
trigger: glob
globs: "services/ml/**"
description: "Coding standards for the FastAPI ML service and the training/experiment pipelines."
---

# Python ML standards (`services/ml`)

- Python 3.12, `uv` and `pyproject.toml` with groups: base (serving), `forecast`, `nlp`, `llm`, `dev`. Pin by lockfile; the Docker image uses the same lockfile.
- `app/` is the **serving** code (FastAPI, Pydantic v2 schemas that match `docs/api/openapi.ml.yaml`). `pipelines/` is **training and experiments** (`python -m pipelines.<module>`). Serving never imports training-only code.
- Type hints everywhere; `ruff` (lint + format) and `mypy` must pass. Public functions have docstrings that cite the thesis equation or section when they implement one.
- All `/extract` and `/forecast` requests require `X-Internal-Key` (constant-time compare); `/health` does not. The service stores no data and makes no outbound calls in production.
- The Gemini/Ollama client lives in `pipelines/extraction` and refuses to run unless `APP_ENV=experiment`. Importing it from `app/` is a bug (NFR5).
- Pure functions for metrics, feature building, cold-start selection and the restock policy so they are unit-testable without models or data.
- Feature code must be leak-free: only data up to the forecast origin. Keep the leakage test green.
- No data files, model binaries or secrets in git. Paths come from config (`DATA_DIR`, `MODELS_DIR`).
- Tests with `pytest`; small synthetic fixtures; no network; no GPU. Name tests after requirement or equation (`test_eq_2_6_seasonal_naive`).
- Dependencies are free and open source only.
