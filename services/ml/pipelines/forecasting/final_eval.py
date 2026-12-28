"""Guarded one-shot final evaluation on the held-out Favorita test split.

Implements E05-S3 and ``.agents/rules/ml-reproducibility.md``:
- The **ONLY** pipeline module permitted to access the held-out test period
  (2017-06-16 .. 2017-08-15, thesis Table 3.9).
- Refuses to execute unless explicitly invoked with ``--confirm-final-test-eval``
  (CLI) or ``confirm_final_test_eval=True`` (Python API).
- Refuses to run a second time when ``reports/forecast/final_test_results.json``
  already exists unless ``--force`` (``force=True``) is also supplied, and logs
  any forced override in the output record.
- Evaluates Seasonal Naive (always) plus optional refit of LightGBM and/or
  Prophet on train+validation (2015-01-01 .. 2017-06-15) using the validation-
  selected hyperparameters, compares on the held-out test period with paired
  Wilcoxon signed-rank test (alpha = 0.05), selects the deployed model via the
  thesis rule, writes ``reports/forecast/final_test_results.json``, and stages
  ``MODELS_DIR/forecast/v1/manifest.json``.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipelines.forecasting.baseline import (
    DEFAULT_SEASON_LENGTH,
    _find_repo_root,
    _resolve_input_dataset,
    get_git_commit,
    get_global_seed,
    get_library_versions,
    hash_dataframe,
    run_seasonal_naive_rolling,
)
from pipelines.forecasting.compare import DEFAULT_ALPHA, DEFAULT_BASELINE_NAME, compare_models
from pipelines.forecasting.features import (
    CATEGORICAL_FEATURE_COLUMNS,
    TABULAR_FEATURE_COLUMNS,
    build_direct_horizon_features,
)
from pipelines.forecasting.fetch_data import resolve_data_dir, sha256_file
from pipelines.forecasting.make_subset import read_dataframe
from pipelines.forecasting.splits import (
    DEFAULT_HORIZON,
    DEFAULT_STEP_DAYS,
    TEST_END,
    TEST_START,
    TRAIN_START,
    VAL_END,
    get_split_rolling_origins,
)
from pipelines.forecasting.train_lgbm import (
    DEFAULT_N_ESTIMATORS,
    _build_training_origins,
    build_forecast_manifest,
    fit_lgbm_booster,
    predict_with_lgbm_booster,
    resolve_models_dir,
)
from pipelines.forecasting.train_prophet import (
    build_prophet_holidays,
    fit_predict_prophet_item,
)

FINAL_RESULTS_FILENAME = "final_test_results.json"


class FinalEvalGuardError(RuntimeError):
    """Raised when ``final_eval`` lacks confirmation or repeats without ``--force``."""


def _enforce_final_eval_guards(
    *,
    confirm_final_test_eval: bool,
    output_json: Path,
    force: bool,
) -> bool:
    """Verify explicit confirmation and one-shot execution lock; return ``True`` if forced."""
    if not confirm_final_test_eval:
        msg = (
            "Refused to access held-out test split (2017-06-16..2017-08-15). "
            "Pass --confirm-final-test-eval (or confirm_final_test_eval=True) only "
            "for the one-shot final evaluation."
        )
        raise FinalEvalGuardError(msg)

    if output_json.is_file() and not force:
        msg = (
            f"Final test evaluation already exists at {output_json}. "
            "The test split must only be used once (thesis Table 3.9). "
            "Pass --force to explicitly override and log the re-run."
        )
        raise FinalEvalGuardError(msg)

    return bool(output_json.is_file() and force)


def run_final_eval(
    df: pd.DataFrame,
    *,
    confirm_final_test_eval: bool = False,
    force: bool = False,
    reports_dir: Path,
    models_dir: Path | None = None,
    holidays_df: pd.DataFrame | None = None,
    data_path: Path | None = None,
    lgbm_params: Mapping[str, Any] | None = None,
    prophet_params_by_item: Mapping[str, Mapping[str, float]] | None = None,
    seed: int | None = None,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    season_length: int = DEFAULT_SEASON_LENGTH,
    alpha: float = DEFAULT_ALPHA,
    release_version: str = "v1",
    repo_root: Path | None = None,
) -> tuple[dict[str, Any], Path]:
    """Run guarded one-shot final evaluation on the held-out test split (2017-06-16..2017-08-15)."""
    reports_dir = reports_dir.expanduser().resolve()
    output_json = reports_dir / FINAL_RESULTS_FILENAME
    was_forced_override = _enforce_final_eval_guards(
        confirm_final_test_eval=confirm_final_test_eval,
        output_json=output_json,
        force=force,
    )

    resolved_seed = get_global_seed(seed)
    random.seed(resolved_seed)
    np.random.seed(resolved_seed)

    reports_dir.mkdir(parents=True, exist_ok=True)
    test_origins = get_split_rolling_origins(
        "test",
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=True,
    )

    predictions_by_model: dict[str, pd.DataFrame] = {}
    timings_by_model: dict[str, dict[str, float]] = {}

    # 1. Seasonal naive baseline (always evaluated)
    t0 = time.perf_counter()
    naive_preds = run_seasonal_naive_rolling(
        df,
        split="test",
        horizon=horizon,
        step_days=step_days,
        season_length=season_length,
        allow_test_eval=True,
    )
    if "family" in df.columns and "family" not in naive_preds.columns:
        family_map = df.drop_duplicates("item_nbr").set_index("item_nbr")["family"].to_dict()
        naive_preds["family"] = naive_preds["item_nbr"].map(family_map).fillna("UNKNOWN")
    naive_infer_s = time.perf_counter() - t0
    naive_preds.to_csv(reports_dir / "test_predictions_seasonal_naive.csv", index=False)
    predictions_by_model[DEFAULT_BASELINE_NAME] = naive_preds
    timings_by_model[DEFAULT_BASELINE_NAME] = {
        "train_seconds": 0.0,
        "infer_seconds": round(naive_infer_s, 4),
    }

    trained_lgbm_booster: Any = None
    item_categories = sorted(int(v) for v in df["item_nbr"].unique().tolist())
    family_categories = (
        sorted(str(v) for v in df["family"].fillna("UNKNOWN").unique().tolist())
        if "family" in df.columns
        else ["UNKNOWN"]
    )

    # 2. Optional LightGBM refit on train + val (2015-01-01 .. 2017-06-15)
    if lgbm_params is not None:
        trainval_origins = _build_training_origins(
            df,
            start_date=TRAIN_START,
            end_date=VAL_END,
            horizon=horizon,
            step_days=step_days,
            allow_test_eval=False,
        )
        trainval_features = build_direct_horizon_features(
            df,
            trainval_origins,
            horizon=horizon,
            holidays_df=holidays_df,
            train_end=VAL_END,
            include_target=True,
            allow_test_eval=False,
            item_categories=item_categories,
            family_categories=family_categories,
        )
        test_features = build_direct_horizon_features(
            df,
            test_origins,
            horizon=horizon,
            holidays_df=holidays_df,
            train_end=VAL_END,
            include_target=True,
            allow_test_eval=True,
            item_categories=item_categories,
            family_categories=family_categories,
        )
        t_train = time.perf_counter()
        n_est = int(lgbm_params.get("best_iteration", DEFAULT_N_ESTIMATORS) or DEFAULT_N_ESTIMATORS)
        trained_lgbm_booster = fit_lgbm_booster(
            trainval_features,
            params=lgbm_params,
            seed=resolved_seed,
            val_df=None,
            n_estimators=n_est,
        )
        lgbm_train_s = time.perf_counter() - t_train

        t_inf = time.perf_counter()
        lgbm_preds = predict_with_lgbm_booster(trained_lgbm_booster, test_features)
        lgbm_infer_s = time.perf_counter() - t_inf
        lgbm_preds.to_csv(reports_dir / "test_predictions_lightgbm.csv", index=False)
        predictions_by_model["lightgbm"] = lgbm_preds
        timings_by_model["lightgbm"] = {
            "train_seconds": round(lgbm_train_s, 4),
            "infer_seconds": round(lgbm_infer_s, 4),
        }

    # 3. Optional Prophet refit on train + val per item
    if prophet_params_by_item is not None:
        prophet_holidays = build_prophet_holidays(holidays_df)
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
        if "family" not in work.columns:
            work["family"] = "UNKNOWN"

        t_prop = time.perf_counter()
        prophet_records: list[dict[str, Any]] = []
        for item_id in item_categories:
            item_params = prophet_params_by_item.get(
                str(item_id),
                {"changepoint_prior_scale": 0.05, "seasonality_prior_scale": 10.0},
            )
            recs, _ = fit_predict_prophet_item(
                work.loc[work["item_nbr"] == item_id].copy(),
                origins=test_origins,
                horizon=horizon,
                params=item_params,
                prophet_holidays=prophet_holidays,
                seed=resolved_seed,
            )
            prophet_records.extend(recs)
        prophet_total_s = time.perf_counter() - t_prop
        prophet_preds = pd.DataFrame(prophet_records)
        prophet_preds.to_csv(reports_dir / "test_predictions_prophet.csv", index=False)
        predictions_by_model["prophet"] = prophet_preds
        timings_by_model["prophet"] = {
            "train_seconds": round(prophet_total_s, 4),
            "infer_seconds": 0.0,
        }

    comparison = compare_models(
        predictions_by_model,
        baseline_name=DEFAULT_BASELINE_NAME,
        timings_by_model=timings_by_model,
        alpha=alpha,
        output_dir=reports_dir,
        prefix="test_comparison",
    )

    data_hash = (
        sha256_file(data_path)
        if data_path is not None and data_path.is_file()
        else hash_dataframe(df)
    )
    evaluated_at = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    date_ranges = {
        "train_val_refit": [TRAIN_START.strftime("%Y-%m-%d"), VAL_END.strftime("%Y-%m-%d")],
        "test": [TEST_START.strftime("%Y-%m-%d"), TEST_END.strftime("%Y-%m-%d")],
        "test_origins": [o.strftime("%Y-%m-%d") for o in test_origins],
    }

    winner = str(comparison["winner"])
    winner_scores = comparison["models"][winner]

    # Package release folder MODELS_DIR/forecast/<release_version>/manifest.json
    release_dir: Path | None = None
    if models_dir is not None:
        release_dir = resolve_models_dir(models_dir) / "forecast" / release_version
        release_dir.mkdir(parents=True, exist_ok=True)
        if winner == "lightgbm" and trained_lgbm_booster is not None:
            trained_lgbm_booster.save_model(str(release_dir / "lightgbm.txt"))
            (release_dir / "features.json").write_text(
                json.dumps(
                    {
                        "feature_columns": list(TABULAR_FEATURE_COLUMNS),
                        "categorical_columns": list(CATEGORICAL_FEATURE_COLUMNS),
                        "item_categories": item_categories,
                        "family_categories": family_categories,
                        "horizon": horizon,
                    },
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
        manifest = build_forecast_manifest(
            model_name=winner,
            model_version=f"{winner}-{release_version}",
            seed=resolved_seed,
            val_mae=float(winner_scores["mae"]),
            val_rmse=float(winner_scores["rmse"]),
            best_params=dict(lgbm_params) if (winner == "lightgbm" and lgbm_params) else {},
            date_ranges=date_ranges,
            data_hash=data_hash,
            trained_at=evaluated_at,
            repo_root=repo_root,
            extra={
                "test_mae": float(winner_scores["mae"]),
                "test_rmse": float(winner_scores["rmse"]),
                "winner_beats_baseline": bool(comparison["winner_beats_baseline"]),
                "winner_reason": comparison["winner_reason"],
            },
        )
        (release_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    final_record: dict[str, Any] = {
        "pipeline": "pipelines.forecasting.final_eval",
        "split": "test",
        "evaluated_at": evaluated_at,
        "seed": resolved_seed,
        "forced_override": was_forced_override,
        "date_ranges": date_ranges,
        "winner": winner,
        "winner_beats_baseline": bool(comparison["winner_beats_baseline"]),
        "winner_reason": comparison["winner_reason"],
        "comparison": comparison,
        "git_commit": get_git_commit(repo_root=repo_root),
        "library_versions": get_library_versions(),
        "data_hash": data_hash,
        "release_dir": str(release_dir) if release_dir is not None else None,
    }

    output_json.write_text(
        json.dumps(final_record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return final_record, output_json


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Guarded one-shot final evaluation on the held-out Favorita test split "
            "(2017-06-16..2017-08-15, thesis Table 3.9, E05-S3)."
        )
    )
    parser.add_argument(
        "--confirm-final-test-eval",
        action="store_true",
        help="Required explicit confirmation flag to unlock the held-out test split.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting an existing final_test_results.json (logged in output).",
    )
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--holidays", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--models-dir", type=Path, default=None)
    parser.add_argument("--lgbm-run-json", type=Path, default=None)
    parser.add_argument("--prophet-run-json", type=Path, default=None)
    parser.add_argument("--release-version", type=str, default="v1")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--horizon", type=int, default=DEFAULT_HORIZON)
    parser.add_argument("--step-days", type=int, default=DEFAULT_STEP_DAYS)
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.final_eval``."""
    args = _build_parser().parse_args(argv)
    repo_root = _find_repo_root()
    reports_dir = (
        args.reports_dir.expanduser().resolve()
        if args.reports_dir is not None
        else repo_root / "reports" / "forecast"
    )

    # Check confirmation guard BEFORE loading any dataset so accidental runs fail immediately
    if not args.confirm_final_test_eval:
        raise FinalEvalGuardError(
            "Refused to run final_eval without --confirm-final-test-eval. "
            "The held-out test split (2017-06-16..2017-08-15) is reserved for one-shot evaluation."
        )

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

    lgbm_params: dict[str, Any] | None = None
    if args.lgbm_run_json is not None and args.lgbm_run_json.is_file():
        run_data = json.loads(args.lgbm_run_json.read_text(encoding="utf-8"))
        lgbm_params = dict(run_data.get("settings", {}).get("best_params", {}))
        if "best_iteration" in run_data.get("settings", {}):
            lgbm_params["best_iteration"] = run_data["settings"]["best_iteration"]

    prophet_params: dict[str, dict[str, float]] | None = None
    if args.prophet_run_json is not None and args.prophet_run_json.is_file():
        run_data = json.loads(args.prophet_run_json.read_text(encoding="utf-8"))
        prophet_params = dict(run_data.get("settings", {}).get("best_params_by_item", {}))

    df = read_dataframe(dataset_path)
    record, out_path = run_final_eval(
        df,
        confirm_final_test_eval=True,
        force=args.force,
        reports_dir=reports_dir,
        models_dir=args.models_dir or resolve_models_dir(),
        holidays_df=holidays_df,
        data_path=dataset_path,
        lgbm_params=lgbm_params,
        prophet_params_by_item=prophet_params,
        seed=args.seed,
        horizon=args.horizon,
        step_days=args.step_days,
        alpha=args.alpha,
        release_version=args.release_version,
        repo_root=repo_root,
    )
    print(f"Final test evaluation complete: winner={record['winner']} -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
