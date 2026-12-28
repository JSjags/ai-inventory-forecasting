"""Global direct multi-horizon LightGBM trainer and validation grid search.

Implements E05-S1 (thesis Section 3.6.1, ``docs/ML_PLAN.md`` Section 3):
- Global direct model across all items with horizon ``h = 1..14`` as a feature.
- 72-setting grid over ``num_leaves`` {15, 31, 63}, ``learning_rate`` {0.03, 0.05, 0.1},
  ``min_child_samples`` {20, 50}, ``feature_fraction`` {0.8, 1.0}, and
  ``objective`` {``regression``, ``tweedie``} (plus a smaller fallback grid per
  thesis Section 3.2.4).
- Deterministic training with seed 42 (Assumption A9, ``GLOBAL_SEED``), up to
  2,000 trees, early stopping 100 rounds on validation MAE, negative predictions
  clipped to 0.0.
- Writes TR10 run record JSON to ``reports/forecast/lgbm_val_run.json``,
  per-item predictions CSV, and saves model + ``features.json`` + ``manifest.json``
  to ``MODELS_DIR/forecast/<version>/``.

``lightgbm`` is imported lazily so serving code and base unit tests run cleanly
without optional training dependencies installed.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipelines.forecasting.baseline import (
    _evaluate_horizon_bands,
    _find_repo_root,
    _resolve_input_dataset,
    get_git_commit,
    get_global_seed,
    get_library_versions,
    hash_dataframe,
)
from pipelines.forecasting.features import (
    CATEGORICAL_FEATURE_COLUMNS,
    TABULAR_FEATURE_COLUMNS,
    build_direct_horizon_features,
)
from pipelines.forecasting.fetch_data import resolve_data_dir, sha256_file
from pipelines.forecasting.make_subset import read_dataframe
from pipelines.forecasting.metrics import evaluate_predictions
from pipelines.forecasting.splits import (
    DEFAULT_HORIZON,
    DEFAULT_STEP_DAYS,
    TRAIN_END,
    TRAIN_START,
    VAL_END,
    VAL_START,
    generate_rolling_origins,
    get_split_bounds,
    get_split_rolling_origins,
)

DEFAULT_NUM_LEAVES: tuple[int, ...] = (15, 31, 63)
DEFAULT_LEARNING_RATES: tuple[float, ...] = (0.03, 0.05, 0.1)
DEFAULT_MIN_CHILD_SAMPLES: tuple[int, ...] = (20, 50)
DEFAULT_FEATURE_FRACTIONS: tuple[float, ...] = (0.8, 1.0)
DEFAULT_OBJECTIVES: tuple[str, ...] = ("regression", "tweedie")

SMALL_NUM_LEAVES: tuple[int, ...] = (15, 31)
SMALL_LEARNING_RATES: tuple[float, ...] = (0.05, 0.1)
SMALL_MIN_CHILD_SAMPLES: tuple[int, ...] = (20,)
SMALL_FEATURE_FRACTIONS: tuple[float, ...] = (0.8,)
SMALL_OBJECTIVES: tuple[str, ...] = ("regression", "tweedie")

DEFAULT_N_ESTIMATORS = 2000
DEFAULT_EARLY_STOPPING_ROUNDS = 100
DEFAULT_MODEL_VERSION = "lgbm-v1"


class MissingOptionalDependencyError(ImportError):
    """Raised when an optional ML training extra (e.g. ``lightgbm``) is not installed."""


def _import_lightgbm() -> Any:
    """Lazily import LightGBM with a clear installation message."""
    try:
        import lightgbm as lgb  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "LightGBM is required for train_lgbm. Install the forecast extra with: "
            "`cd services/ml && uv sync --extra forecast`."
        )
        raise MissingOptionalDependencyError(msg) from exc
    return lgb


def build_lgbm_param_grid(
    *,
    small_grid: bool = False,
    num_leaves: Sequence[int] | None = None,
    learning_rates: Sequence[float] | None = None,
    min_child_samples: Sequence[int] | None = None,
    feature_fractions: Sequence[float] | None = None,
    objectives: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Build the LightGBM validation hyperparameter grid (thesis Section 3.6.1).

    Default full grid has ``3 x 3 x 2 x 2 x 2 = 72`` combinations; ``small_grid=True``
    returns an 8-setting fallback grid (thesis Section 3.2.4).
    """
    leaves_vals = (
        list(num_leaves)
        if num_leaves is not None
        else list(SMALL_NUM_LEAVES if small_grid else DEFAULT_NUM_LEAVES)
    )
    lr_vals = (
        list(learning_rates)
        if learning_rates is not None
        else list(SMALL_LEARNING_RATES if small_grid else DEFAULT_LEARNING_RATES)
    )
    min_child_vals = (
        list(min_child_samples)
        if min_child_samples is not None
        else list(SMALL_MIN_CHILD_SAMPLES if small_grid else DEFAULT_MIN_CHILD_SAMPLES)
    )
    ff_vals = (
        list(feature_fractions)
        if feature_fractions is not None
        else list(SMALL_FEATURE_FRACTIONS if small_grid else DEFAULT_FEATURE_FRACTIONS)
    )
    obj_vals = (
        list(objectives)
        if objectives is not None
        else list(SMALL_OBJECTIVES if small_grid else DEFAULT_OBJECTIVES)
    )

    grid: list[dict[str, Any]] = []
    for leaves, lr, mcs, ff, obj in itertools.product(
        leaves_vals, lr_vals, min_child_vals, ff_vals, obj_vals
    ):
        grid.append(
            {
                "num_leaves": int(leaves),
                "learning_rate": float(lr),
                "min_child_samples": int(mcs),
                "feature_fraction": float(ff),
                "objective": str(obj),
            }
        )
    return grid


def resolve_models_dir(models_dir: Path | None = None) -> Path:
    """Resolve the model artifact root directory from arg, ``MODELS_DIR``, or default."""
    if models_dir is not None:
        return models_dir.expanduser().resolve()
    env_val = os.environ.get("MODELS_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "models"


def build_forecast_manifest(
    *,
    model_name: str,
    model_version: str,
    seed: int,
    val_mae: float,
    val_rmse: float,
    best_params: Mapping[str, Any],
    date_ranges: Mapping[str, Any],
    data_hash: str,
    trained_at: str | None = None,
    repo_root: Path | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a TR9 ``manifest.json`` payload for a packaged forecast model."""
    timestamp = (
        trained_at
        if trained_at is not None
        else datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    payload: dict[str, Any] = {
        "model_name": model_name,
        "model_version": model_version,
        "version": model_version,  # Compatibility with app/forecasting.py discovery
        "trained_at": timestamp,
        "seed": int(seed),
        "val_mae": float(val_mae),
        "val_rmse": float(val_rmse),
        "best_params": dict(best_params),
        "date_ranges": dict(date_ranges),
        "library_versions": get_library_versions(),
        "git_commit": get_git_commit(repo_root=repo_root),
        "data_hash": data_hash,
    }
    if extra:
        payload.update(extra)
    return payload


def _build_training_origins(
    df: pd.DataFrame,
    *,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    horizon: int,
    step_days: int,
    allow_test_eval: bool = False,
) -> list[pd.Timestamp]:
    """Generate leakage-safe rolling origins inside ``[start_date + 28d, end_date]``."""
    data_min = pd.Timestamp(pd.to_datetime(df["date"]).min()).normalize()
    first_usable_target = max(start_date, data_min + pd.Timedelta(days=29))
    if first_usable_target + pd.Timedelta(days=horizon - 1) > end_date:
        first_usable_target = start_date
    return generate_rolling_origins(
        first_usable_target,
        end_date,
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=allow_test_eval,
    )


def fit_lgbm_booster(
    train_df: pd.DataFrame,
    *,
    params: Mapping[str, Any],
    seed: int,
    val_df: pd.DataFrame | None = None,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    early_stopping_rounds: int = DEFAULT_EARLY_STOPPING_ROUNDS,
    n_jobs: int = -1,
    feature_columns: Sequence[str] = TABULAR_FEATURE_COLUMNS,
) -> Any:
    """Fit a deterministic LightGBM ``Booster`` on direct multi-horizon tabular rows."""
    lgb = _import_lightgbm()

    feature_cols = list(feature_columns)
    cat_cols = [c for c in CATEGORICAL_FEATURE_COLUMNS if c in feature_cols]

    train_open = (
        train_df.loc[~train_df["is_closed"].astype(bool)] if "is_closed" in train_df else train_df
    )
    x_train = train_open.loc[:, feature_cols]
    y_train = train_open["y_true"].to_numpy(dtype=np.float64)

    train_dataset = lgb.Dataset(
        x_train,
        label=y_train,
        categorical_feature=cat_cols,
        free_raw_data=False,
    )

    lgb_params: dict[str, Any] = {
        "objective": str(params.get("objective", "regression")),
        "metric": "l1",
        "num_leaves": int(params.get("num_leaves", 31)),
        "learning_rate": float(params.get("learning_rate", 0.05)),
        "min_child_samples": int(params.get("min_child_samples", 20)),
        "feature_fraction": float(params.get("feature_fraction", 1.0)),
        "deterministic": True,
        "force_col_wise": True,
        "seed": int(seed),
        "feature_fraction_seed": int(seed),
        "bagging_seed": int(seed),
        "data_random_seed": int(seed),
        "num_threads": int(n_jobs) if n_jobs > 0 else 0,
        "verbosity": -1,
    }
    if lgb_params["objective"] == "tweedie":
        lgb_params["tweedie_variance_power"] = float(params.get("tweedie_variance_power", 1.5))

    valid_sets: list[Any] = []
    callbacks: list[Any] = [lgb.log_evaluation(period=0)]
    if val_df is not None and not val_df.empty:
        val_open = (
            val_df.loc[~val_df["is_closed"].astype(bool)] if "is_closed" in val_df else val_df
        )
        if not val_open.empty:
            val_dataset = lgb.Dataset(
                val_open.loc[:, feature_cols],
                label=val_open["y_true"].to_numpy(dtype=np.float64),
                categorical_feature=cat_cols,
                reference=train_dataset,
                free_raw_data=False,
            )
            valid_sets.append(val_dataset)
            callbacks.append(
                lgb.early_stopping(stopping_rounds=early_stopping_rounds, verbose=False)
            )

    booster = lgb.train(
        params=lgb_params,
        train_set=train_dataset,
        num_boost_round=int(n_estimators),
        valid_sets=valid_sets if valid_sets else None,
        callbacks=callbacks,
    )
    return booster


def predict_with_lgbm_booster(
    booster: Any,
    feature_df: pd.DataFrame,
    *,
    feature_columns: Sequence[str] = TABULAR_FEATURE_COLUMNS,
) -> pd.DataFrame:
    """Predict with a trained LightGBM booster, clipping negative forecasts to ``0.0``."""
    x_eval = feature_df.loc[:, list(feature_columns)]
    best_iter = getattr(booster, "best_iteration", None)
    raw_preds = booster.predict(x_eval, num_iteration=best_iter if best_iter else None)
    clipped = np.clip(np.asarray(raw_preds, dtype=np.float64), 0.0, None)

    out = pd.DataFrame(
        {
            "item_nbr": feature_df["item_nbr"].astype(np.int64),
            "origin_date": pd.to_datetime(feature_df["origin_date"]).dt.strftime("%Y-%m-%d"),
            "target_date": pd.to_datetime(feature_df["target_date"]).dt.strftime("%Y-%m-%d"),
            "horizon": feature_df["horizon"].astype(np.int64),
            "y_true": feature_df["y_true"].astype(np.float64)
            if "y_true" in feature_df.columns
            else np.nan,
            "y_pred": clipped,
            "is_closed": feature_df["is_closed"].astype(bool)
            if "is_closed" in feature_df.columns
            else False,
        }
    )
    if "family" in feature_df.columns:
        out["family"] = feature_df["family"].astype(str)
    return out


def train_and_validate_lgbm(
    df: pd.DataFrame,
    *,
    holidays_df: pd.DataFrame | None = None,
    reports_dir: Path,
    models_dir: Path | None = None,
    runs_dir: Path | None = None,
    data_path: Path | None = None,
    model_version: str = DEFAULT_MODEL_VERSION,
    seed: int | None = None,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    train_step_days: int = DEFAULT_STEP_DAYS,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    early_stopping_rounds: int = DEFAULT_EARLY_STOPPING_ROUNDS,
    param_grid: Sequence[Mapping[str, Any]] | None = None,
    small_grid: bool = False,
    n_jobs: int = -1,
    repo_root: Path | None = None,
) -> tuple[dict[str, Any], pd.DataFrame, Path]:
    """Tune global LightGBM on Table 3.9 validation and package the winning artifact.

    Never touches the test period (2017-06-16..2017-08-15).
    """
    resolved_seed = get_global_seed(seed)
    random.seed(resolved_seed)
    np.random.seed(resolved_seed)

    train_start, train_end = get_split_bounds("train")
    val_start, val_end = get_split_bounds("val")

    item_categories = sorted(int(v) for v in df["item_nbr"].unique().tolist())
    family_categories = (
        sorted(str(v) for v in df["family"].fillna("UNKNOWN").unique().tolist())
        if "family" in df.columns
        else ["UNKNOWN"]
    )

    train_origins = _build_training_origins(
        df,
        start_date=train_start,
        end_date=train_end,
        horizon=horizon,
        step_days=train_step_days,
        allow_test_eval=False,
    )
    val_origins = get_split_rolling_origins(
        "val",
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=False,
    )

    train_features = build_direct_horizon_features(
        df,
        train_origins,
        horizon=horizon,
        holidays_df=holidays_df,
        train_end=train_end,
        include_target=True,
        allow_test_eval=False,
        item_categories=item_categories,
        family_categories=family_categories,
    )
    val_features = build_direct_horizon_features(
        df,
        val_origins,
        horizon=horizon,
        holidays_df=holidays_df,
        train_end=train_end,
        include_target=True,
        allow_test_eval=False,
        item_categories=item_categories,
        family_categories=family_categories,
    )

    grid = (
        [dict(p) for p in param_grid]
        if param_grid is not None
        else build_lgbm_param_grid(small_grid=small_grid)
    )
    if not grid:
        msg = "LightGBM hyperparameter grid cannot be empty."
        raise ValueError(msg)

    trials: list[dict[str, Any]] = []
    best_booster: Any = None
    best_params: dict[str, Any] | None = None
    best_preds_df: pd.DataFrame | None = None
    best_metrics: dict[str, float | int] | None = None
    best_train_seconds = 0.0
    best_infer_seconds = 0.0

    grid_start = time.perf_counter()
    for trial_idx, params in enumerate(grid):
        t0 = time.perf_counter()
        booster = fit_lgbm_booster(
            train_features,
            params=params,
            seed=resolved_seed,
            val_df=val_features,
            n_estimators=n_estimators,
            early_stopping_rounds=early_stopping_rounds,
            n_jobs=n_jobs,
        )
        train_s = time.perf_counter() - t0

        t1 = time.perf_counter()
        preds_df = predict_with_lgbm_booster(booster, val_features)
        infer_s = time.perf_counter() - t1

        metrics = evaluate_predictions(preds_df)
        trial_record = {
            "trial_index": trial_idx,
            "params": dict(params),
            "val_mae": float(metrics["mae"]),
            "val_rmse": float(metrics["rmse"]),
            "best_iteration": int(getattr(booster, "best_iteration", 0) or 0),
            "train_seconds": round(train_s, 4),
            "infer_seconds": round(infer_s, 4),
        }
        trials.append(trial_record)

        # Selection rule (thesis 3.6.1): lowest val MAE, val RMSE breaks ties
        is_better = best_metrics is None or (
            (float(metrics["mae"]), float(metrics["rmse"]))
            < (float(best_metrics["mae"]), float(best_metrics["rmse"]))
        )
        if is_better:
            best_booster = booster
            best_params = dict(params)
            best_preds_df = preds_df
            best_metrics = metrics
            best_train_seconds = train_s
            best_infer_seconds = infer_s

    total_grid_seconds = time.perf_counter() - grid_start
    assert best_booster is not None
    assert best_params is not None
    assert best_preds_df is not None
    assert best_metrics is not None

    data_hash = (
        sha256_file(data_path)
        if data_path is not None and data_path.is_file()
        else hash_dataframe(df)
    )
    date_ranges = {
        "train": [train_start.strftime("%Y-%m-%d"), train_end.strftime("%Y-%m-%d")],
        "val": [val_start.strftime("%Y-%m-%d"), val_end.strftime("%Y-%m-%d")],
        "val_origins": [o.strftime("%Y-%m-%d") for o in val_origins],
    }

    # Save reports (run record + per-item predictions CSV)
    reports_dir.mkdir(parents=True, exist_ok=True)
    preds_csv = reports_dir / "lgbm_val_predictions.csv"
    best_preds_df.to_csv(preds_csv, index=False)

    # Save model artifact + features.json + manifest.json under MODELS_DIR/forecast/<version>/
    resolved_models_dir = resolve_models_dir(models_dir)
    release_dir = resolved_models_dir / "forecast" / model_version
    release_dir.mkdir(parents=True, exist_ok=True)
    model_file = release_dir / "lightgbm.txt"
    best_booster.save_model(str(model_file), num_iteration=best_booster.best_iteration)

    features_meta = {
        "feature_columns": list(TABULAR_FEATURE_COLUMNS),
        "categorical_columns": list(CATEGORICAL_FEATURE_COLUMNS),
        "item_categories": item_categories,
        "family_categories": family_categories,
        "horizon": horizon,
    }
    (release_dir / "features.json").write_text(
        json.dumps(features_meta, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    manifest = build_forecast_manifest(
        model_name="lightgbm",
        model_version=model_version,
        seed=resolved_seed,
        val_mae=float(best_metrics["mae"]),
        val_rmse=float(best_metrics["rmse"]),
        best_params=best_params,
        date_ranges=date_ranges,
        data_hash=data_hash,
        repo_root=repo_root,
        extra={
            "artifact_file": "lightgbm.txt",
            "best_iteration": int(getattr(best_booster, "best_iteration", 0) or 0),
        },
    )
    (release_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    bands = _evaluate_horizon_bands(best_preds_df)
    run_id = f"e05_lightgbm_val_seed{resolved_seed}"
    run_record: dict[str, Any] = {
        "run_id": run_id,
        "pipeline": "pipelines.forecasting.train_lgbm",
        "model": "lightgbm",
        "model_version": model_version,
        "split": "val",
        "seed": resolved_seed,
        "settings": {
            "horizon": horizon,
            "step_days": step_days,
            "train_step_days": train_step_days,
            "n_estimators": n_estimators,
            "early_stopping_rounds": early_stopping_rounds,
            "grid_size": len(grid),
            "best_params": best_params,
            "best_iteration": int(getattr(best_booster, "best_iteration", 0) or 0),
        },
        "date_ranges": date_ranges,
        "scores": {
            "val_mae": float(best_metrics["mae"]),
            "val_rmse": float(best_metrics["rmse"]),
            "n_evaluated": int(best_metrics["n_evaluated"]),
            "n_closed_excluded": int(best_metrics["n_closed_excluded"]),
            **bands,
        },
        "timings": {
            "best_train_seconds": round(best_train_seconds, 4),
            "best_infer_seconds": round(best_infer_seconds, 4),
            "total_grid_seconds": round(total_grid_seconds, 4),
        },
        "trials": trials,
        "git_commit": get_git_commit(repo_root=repo_root),
        "library_versions": get_library_versions(),
        "data_hash": data_hash,
        "item_count": len(item_categories),
        "predictions_csv": str(preds_csv),
        "model_dir": str(release_dir),
    }

    run_json = reports_dir / "lgbm_val_run.json"
    run_json.write_text(json.dumps(run_record, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if runs_dir is not None:
        runs_dir.mkdir(parents=True, exist_ok=True)
        (runs_dir / f"{run_id}.json").write_text(
            json.dumps(run_record, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    return run_record, best_preds_df, run_json


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tune global LightGBM forecasting model on Table 3.9 validation split (E05-S1)."
    )
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--holidays", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--runs-dir", type=Path, default=None)
    parser.add_argument("--models-dir", type=Path, default=None)
    parser.add_argument("--model-version", type=str, default=DEFAULT_MODEL_VERSION)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--horizon", type=int, default=DEFAULT_HORIZON)
    parser.add_argument("--step-days", type=int, default=DEFAULT_STEP_DAYS)
    parser.add_argument("--train-step-days", type=int, default=DEFAULT_STEP_DAYS)
    parser.add_argument("--n-estimators", type=int, default=DEFAULT_N_ESTIMATORS)
    parser.add_argument("--early-stopping-rounds", type=int, default=DEFAULT_EARLY_STOPPING_ROUNDS)
    parser.add_argument("--small-grid", action="store_true")
    parser.add_argument("--n-jobs", type=int, default=-1)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.train_lgbm``."""
    args = _build_parser().parse_args(argv)
    repo_root = _find_repo_root()
    data_dir = resolve_data_dir(args.data_dir)
    dataset_path = _resolve_input_dataset(data_dir, args.input)
    if not dataset_path.is_file():
        msg = (
            f"Processed Favorita subset not found at {dataset_path}. "
            "Run `python -m pipelines.forecasting.make_subset` first."
        )
        raise FileNotFoundError(msg)

    holidays_df: pd.DataFrame | None = None
    holidays_path = args.holidays or (data_dir / "raw" / "holidays_events.csv")
    if holidays_path.is_file():
        holidays_df = pd.read_csv(holidays_path)

    reports_dir = (
        args.reports_dir.expanduser().resolve()
        if args.reports_dir is not None
        else repo_root / "reports" / "forecast"
    )
    runs_dir = (
        args.runs_dir.expanduser().resolve()
        if args.runs_dir is not None
        else repo_root / "reports" / "runs"
    )

    df = read_dataframe(dataset_path)
    record, _, run_json = train_and_validate_lgbm(
        df,
        holidays_df=holidays_df,
        reports_dir=reports_dir,
        models_dir=args.models_dir,
        runs_dir=runs_dir,
        data_path=dataset_path,
        model_version=args.model_version,
        seed=args.seed,
        horizon=args.horizon,
        step_days=args.step_days,
        train_step_days=args.train_step_days,
        n_estimators=args.n_estimators,
        early_stopping_rounds=args.early_stopping_rounds,
        small_grid=args.small_grid,
        n_jobs=args.n_jobs,
        repo_root=repo_root,
    )
    scores = record["scores"]
    print(
        f"LightGBM validation complete ({TRAIN_START.date()}..{TRAIN_END.date()} -> "
        f"{VAL_START.date()}..{VAL_END.date()}): "
        f"MAE={scores['val_mae']:.4f}, RMSE={scores['val_rmse']:.4f}. "
        f"Run record: {run_json}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
