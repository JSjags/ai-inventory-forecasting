"""Per-item Prophet trainer and validation hyperparameter grid search.

Implements E05-S2 (thesis Section 3.6.1, ``docs/ML_PLAN.md`` Section 3):
- One Prophet model per item with weekly and yearly seasonality, Ecuadorian
  holidays from ``holidays_events``, and ``onpromotion`` as an extra regressor.
- Negative forecasts clipped to ``0.0``.
- 12-setting grid: ``changepoint_prior_scale`` in {0.01, 0.05, 0.1, 0.5} x
  ``seasonality_prior_scale`` in {1.0, 5.0, 10.0} (plus a smaller fallback grid
  per thesis Section 3.2.4).
- Deterministic seed (42, Assumption A9), parallelizable over items, saved with
  Prophet ``model_to_json`` per item + ``manifest.json`` under
  ``MODELS_DIR/forecast/<version>/``.

``prophet`` is imported lazily so serving code and base unit tests never fail
when the optional ``forecast`` extra is not installed.
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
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
    get_split_bounds,
    get_split_rolling_origins,
)
from pipelines.forecasting.train_lgbm import (
    MissingOptionalDependencyError,
    build_forecast_manifest,
    resolve_models_dir,
)

DEFAULT_CHANGEPOINT_PRIOR_SCALES: tuple[float, ...] = (0.01, 0.05, 0.1, 0.5)
DEFAULT_SEASONALITY_PRIOR_SCALES: tuple[float, ...] = (1.0, 5.0, 10.0)

SMALL_CHANGEPOINT_PRIOR_SCALES: tuple[float, ...] = (0.05, 0.1)
SMALL_SEASONALITY_PRIOR_SCALES: tuple[float, ...] = (1.0, 10.0)

DEFAULT_PROPHET_VERSION = "prophet-v1"


def _import_prophet() -> tuple[Any, Any]:
    """Lazily import ``Prophet`` and ``model_to_json``."""
    try:
        from prophet import Prophet  # type: ignore[import-not-found]
        from prophet.serialize import model_to_json  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "Prophet is required for train_prophet. Install the forecast extra with: "
            "`cd services/ml && uv sync --extra forecast`."
        )
        raise MissingOptionalDependencyError(msg) from exc
    return Prophet, model_to_json


def build_prophet_param_grid(
    *,
    small_grid: bool = False,
    changepoint_prior_scales: Sequence[float] | None = None,
    seasonality_prior_scales: Sequence[float] | None = None,
) -> list[dict[str, float]]:
    """Build the 12-setting Prophet hyperparameter grid (thesis Section 3.6.1)."""
    cps_vals = (
        list(changepoint_prior_scales)
        if changepoint_prior_scales is not None
        else list(
            SMALL_CHANGEPOINT_PRIOR_SCALES if small_grid else DEFAULT_CHANGEPOINT_PRIOR_SCALES
        )
    )
    sps_vals = (
        list(seasonality_prior_scales)
        if seasonality_prior_scales is not None
        else list(
            SMALL_SEASONALITY_PRIOR_SCALES if small_grid else DEFAULT_SEASONALITY_PRIOR_SCALES
        )
    )
    return [
        {
            "changepoint_prior_scale": float(cps),
            "seasonality_prior_scale": float(sps),
        }
        for cps, sps in itertools.product(cps_vals, sps_vals)
    ]


def build_prophet_holidays(holidays_df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Convert Favorita ``holidays_events`` into Prophet's ``[holiday, ds]`` DataFrame.

    Follows Favorita conventions (thesis Section 3.5.4): excludes un-observed
    ``transferred == True`` rows and compensatory ``Work Day`` rows.
    """
    if holidays_df is None or holidays_df.empty:
        return None

    work = holidays_df.copy()
    if "transferred" in work.columns:
        transferred = work["transferred"].astype(str).str.strip().str.lower().isin({"true", "1"})
        work = work.loc[~transferred]
    if "type" in work.columns:
        work = work.loc[work["type"].astype(str).str.strip().str.lower() != "work day"]

    if work.empty:
        return None

    label_col = "description" if "description" in work.columns else "type"
    labels = (
        work[label_col].fillna("ecuador_holiday").astype(str)
        if label_col in work.columns
        else pd.Series("ecuador_holiday", index=work.index)
    )
    out = pd.DataFrame(
        {
            "holiday": labels.str.strip().replace("", "ecuador_holiday"),
            "ds": pd.to_datetime(work["date"]).dt.normalize(),
        }
    )
    return out.drop_duplicates(subset=["holiday", "ds"]).reset_index(drop=True)


def fit_predict_prophet_item(
    item_df: pd.DataFrame,
    *,
    origins: Sequence[pd.Timestamp],
    horizon: int,
    params: Mapping[str, float],
    prophet_holidays: pd.DataFrame | None,
    seed: int,
) -> tuple[list[dict[str, Any]], Any]:
    """Fit Prophet per rolling origin for a single item and return forecast records + last model.

    For each origin ``T``, Prophet is fitted strictly on rows with ``date <= T``
    (never inspecting future sales) and predicts ``T + 1 .. T + horizon`` using
    the scheduled ``onpromotion`` regressor. Negative predictions are clipped to 0.
    """
    prophet_cls, _ = _import_prophet()

    item_id = int(item_df["item_nbr"].iloc[0])
    family = str(item_df["family"].iloc[0]) if "family" in item_df.columns else "UNKNOWN"

    work = item_df.sort_values("date", kind="mergesort").drop_duplicates(subset=["date"])
    indexed = work.set_index("date")

    records: list[dict[str, Any]] = []
    last_model: Any = None

    for origin_ts in origins:
        hist = work.loc[work["date"] <= origin_ts]
        if hist.empty:
            continue

        train_frame = pd.DataFrame(
            {
                "ds": hist["date"],
                "y": hist["unit_sales"].astype(np.float64),
                "onpromotion": hist["onpromotion"].astype(np.float64),
            }
        )

        np.random.seed(seed)
        model = prophet_cls(
            weekly_seasonality=True,
            yearly_seasonality=True,
            daily_seasonality=False,
            holidays=prophet_holidays,
            changepoint_prior_scale=float(params["changepoint_prior_scale"]),
            seasonality_prior_scale=float(params["seasonality_prior_scale"]),
        )
        model.add_regressor("onpromotion")
        model.fit(train_frame)
        last_model = model

        idx_dates = indexed.index.tolist()
        promo_map: dict[pd.Timestamp, float] = {
            pd.Timestamp(dt): float(val)
            for dt, val in zip(idx_dates, indexed["onpromotion"].tolist(), strict=True)
        }
        sales_map: dict[pd.Timestamp, float] = {
            pd.Timestamp(dt): float(val)
            for dt, val in zip(idx_dates, indexed["unit_sales"].tolist(), strict=True)
        }
        closed_map: dict[pd.Timestamp, bool] = (
            {
                pd.Timestamp(dt): bool(val)
                for dt, val in zip(idx_dates, indexed["is_closed"].tolist(), strict=True)
            }
            if "is_closed" in indexed.columns
            else {}
        )

        target_dates = [origin_ts + pd.Timedelta(days=h) for h in range(1, horizon + 1)]
        future_promos = [promo_map.get(dt, 0.0) for dt in target_dates]
        future = pd.DataFrame({"ds": target_dates, "onpromotion": future_promos})
        fc = model.predict(future)
        yhat = np.clip(fc["yhat"].to_numpy(dtype=np.float64), 0.0, None)

        for h_idx, target_dt in enumerate(target_dates, start=1):
            y_true = sales_map.get(target_dt, 0.0)
            is_closed = closed_map.get(target_dt, False)
            records.append(
                {
                    "item_nbr": item_id,
                    "family": family,
                    "origin_date": origin_ts.strftime("%Y-%m-%d"),
                    "target_date": target_dt.strftime("%Y-%m-%d"),
                    "horizon": h_idx,
                    "y_true": y_true,
                    "y_pred": float(yhat[h_idx - 1]),
                    "is_closed": is_closed,
                }
            )

    return records, last_model


def train_and_validate_prophet(
    df: pd.DataFrame,
    *,
    holidays_df: pd.DataFrame | None = None,
    reports_dir: Path,
    models_dir: Path | None = None,
    runs_dir: Path | None = None,
    data_path: Path | None = None,
    model_version: str = DEFAULT_PROPHET_VERSION,
    seed: int | None = None,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    param_grid: Sequence[Mapping[str, float]] | None = None,
    small_grid: bool = False,
    n_jobs: int = 1,
    repo_root: Path | None = None,
) -> tuple[dict[str, Any], pd.DataFrame, Path]:
    """Tune per-item Prophet models on Table 3.9 validation and save JSON artifacts."""
    _, model_to_json = _import_prophet()

    resolved_seed = get_global_seed(seed)
    random.seed(resolved_seed)
    np.random.seed(resolved_seed)

    train_start, train_end = get_split_bounds("train")
    val_start, val_end = get_split_bounds("val")
    val_origins = get_split_rolling_origins(
        "val",
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=False,
    )

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    work["item_nbr"] = work["item_nbr"].astype(np.int64)
    work["unit_sales"] = pd.to_numeric(work["unit_sales"], errors="coerce").fillna(0.0)
    if "onpromotion" not in work.columns:
        work["onpromotion"] = 0.0
    else:
        work["onpromotion"] = (
            work["onpromotion"]
            .map(lambda v: 1.0 if str(v).strip().lower() in {"1", "true", "yes"} else 0.0)
            .astype(np.float64)
        )
    if "is_closed" not in work.columns:
        work["is_closed"] = False
    else:
        work["is_closed"] = work["is_closed"].astype(bool)
    if "family" not in work.columns:
        work["family"] = "UNKNOWN"

    # Never expose test dates to Prophet during validation tuning
    work = work.loc[work["date"] <= val_end].copy()

    prophet_holidays = build_prophet_holidays(holidays_df)
    grid = (
        [dict(p) for p in param_grid]
        if param_grid is not None
        else build_prophet_param_grid(small_grid=small_grid)
    )
    if not grid:
        msg = "Prophet hyperparameter grid cannot be empty."
        raise ValueError(msg)

    items = sorted(int(v) for v in work["item_nbr"].unique().tolist())
    item_frames = {item_id: work.loc[work["item_nbr"] == item_id].copy() for item_id in items}

    def _tune_single_item(item_id: int) -> tuple[int, dict[str, float], list[dict[str, Any]], Any]:
        item_data = item_frames[item_id]
        best_item_params: dict[str, float] | None = None
        best_item_records: list[dict[str, Any]] = []
        best_item_model: Any = None
        best_score: tuple[float, float] | None = None

        for params in grid:
            recs, fitted_model = fit_predict_prophet_item(
                item_data,
                origins=val_origins,
                horizon=horizon,
                params=params,
                prophet_holidays=prophet_holidays,
                seed=resolved_seed,
            )
            if not recs:
                continue
            item_preds_df = pd.DataFrame(recs)
            metrics = evaluate_predictions(item_preds_df)
            score = (float(metrics["mae"]), float(metrics["rmse"]))
            if best_score is None or score < best_score:
                best_score = score
                best_item_params = dict(params)
                best_item_records = recs
                best_item_model = fitted_model

        assert best_item_params is not None
        return item_id, best_item_params, best_item_records, best_item_model

    t_start = time.perf_counter()
    if n_jobs > 1 and len(items) > 1:
        with ThreadPoolExecutor(max_workers=min(n_jobs, len(items))) as pool:
            tuned = list(pool.map(_tune_single_item, items))
    else:
        tuned = [_tune_single_item(item_id) for item_id in items]
    total_seconds = time.perf_counter() - t_start

    all_records: list[dict[str, Any]] = []
    best_params_by_item: dict[str, dict[str, float]] = {}

    resolved_models_dir = resolve_models_dir(models_dir)
    release_dir = resolved_models_dir / "forecast" / model_version
    prophet_models_dir = release_dir / "prophet"
    prophet_models_dir.mkdir(parents=True, exist_ok=True)

    for item_id, item_params, item_recs, item_model in tuned:
        best_params_by_item[str(item_id)] = item_params
        all_records.extend(item_recs)
        if item_model is not None:
            (prophet_models_dir / f"{item_id}.json").write_text(
                model_to_json(item_model),
                encoding="utf-8",
            )

    preds_df = pd.DataFrame(all_records)
    overall = evaluate_predictions(preds_df)
    bands = _evaluate_horizon_bands(preds_df)

    reports_dir.mkdir(parents=True, exist_ok=True)
    preds_csv = reports_dir / "prophet_val_predictions.csv"
    preds_df.to_csv(preds_csv, index=False)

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

    manifest = build_forecast_manifest(
        model_name="prophet",
        model_version=model_version,
        seed=resolved_seed,
        val_mae=float(overall["mae"]),
        val_rmse=float(overall["rmse"]),
        best_params={"per_item_count": len(best_params_by_item)},
        date_ranges=date_ranges,
        data_hash=data_hash,
        repo_root=repo_root,
        extra={"artifact_dir": "prophet", "best_params_by_item": best_params_by_item},
    )
    (release_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    run_id = f"e05_prophet_val_seed{resolved_seed}"
    run_record: dict[str, Any] = {
        "run_id": run_id,
        "pipeline": "pipelines.forecasting.train_prophet",
        "model": "prophet",
        "model_version": model_version,
        "split": "val",
        "seed": resolved_seed,
        "settings": {
            "horizon": horizon,
            "step_days": step_days,
            "grid_size": len(grid),
            "small_grid": small_grid,
            "best_params_by_item": best_params_by_item,
        },
        "date_ranges": date_ranges,
        "scores": {
            "val_mae": float(overall["mae"]),
            "val_rmse": float(overall["rmse"]),
            "n_evaluated": int(overall["n_evaluated"]),
            "n_closed_excluded": int(overall["n_closed_excluded"]),
            **bands,
        },
        "timings": {
            "total_seconds": round(total_seconds, 4),
        },
        "git_commit": get_git_commit(repo_root=repo_root),
        "library_versions": get_library_versions(),
        "data_hash": data_hash,
        "item_count": len(items),
        "predictions_csv": str(preds_csv),
        "model_dir": str(release_dir),
    }

    run_json = reports_dir / "prophet_val_run.json"
    run_json.write_text(json.dumps(run_record, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if runs_dir is not None:
        runs_dir.mkdir(parents=True, exist_ok=True)
        (runs_dir / f"{run_id}.json").write_text(
            json.dumps(run_record, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    return run_record, preds_df, run_json


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tune per-item Prophet models on Table 3.9 validation split (E05-S2)."
    )
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--holidays", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--runs-dir", type=Path, default=None)
    parser.add_argument("--models-dir", type=Path, default=None)
    parser.add_argument("--model-version", type=str, default=DEFAULT_PROPHET_VERSION)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--horizon", type=int, default=DEFAULT_HORIZON)
    parser.add_argument("--step-days", type=int, default=DEFAULT_STEP_DAYS)
    parser.add_argument("--small-grid", action="store_true")
    parser.add_argument("--n-jobs", type=int, default=1)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.train_prophet``."""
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
    record, _, run_json = train_and_validate_prophet(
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
        small_grid=args.small_grid,
        n_jobs=args.n_jobs,
        repo_root=repo_root,
    )
    scores = record["scores"]
    print(
        f"Prophet validation complete ({TRAIN_START.date()}..{TRAIN_END.date()} -> "
        f"{VAL_START.date()}..{VAL_END.date()}): "
        f"MAE={scores['val_mae']:.4f}, RMSE={scores['val_rmse']:.4f}. "
        f"Run record: {run_json}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
