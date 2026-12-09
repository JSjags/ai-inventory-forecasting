# services/ml: FastAPI ML service and pipelines

`app/` serves `/extract`, `/forecast`, `/health` (internal only, `X-Internal-Key` required except `/health`). `pipelines/` holds training and experiments, run as `python -m pipelines.<module>` and never imported by `app/`. Rules: `.agents/rules/coding-python.md`, `.agents/rules/ml-reproducibility.md`. Contract: `docs/api/openapi.ml.yaml`. Plan: `docs/ML_PLAN.md`.

```
app/            serving (config, routers, schemas, forecast methods, extractor)
pipelines/      forecasting, extraction, notes, simulation, usability, report, final_eval
models/         versioned releases (gitignored binaries; manifest.json committed)
data/           raw, processed, notes (gitignored; see data/README.md)
notebooks/      thin Colab/Kaggle wrappers that call pipelines
tests/          pytest
```

```bash
make ml-install   # uv venv + dev install
make ml-test      # ruff + mypy + pytest
make ml-run       # uvicorn app.main:app --reload
```

Extras: `uv pip install -e ".[forecast]"`, `".[nlp]"`, `".[llm]"`, `".[data]"`. Lockfile and CUDA/CPU torch choice are set in E00/E07. Python 3.12.
