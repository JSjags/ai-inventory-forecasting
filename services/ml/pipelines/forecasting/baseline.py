"""Seasonal naive validation baseline and deterministic run record writer.

Implements E04-S3 (docs/tasks/E04-favorita-baseline.md, thesis Equation 2.6,
Table 3.9, Section 3.7.1, TR10). Run as
``python -m pipelines.forecasting.baseline``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipelines.forecasting.fetch_data import resolve_data_dir, sha256_file
from pipelines.forecasting.make_subset import DEFAULT_SUBSET_FILENAME, read_dataframe
from pipelines.forecasting.metrics import evaluate_predictions, seasonal_naive_forecast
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

DEFAULT_GLOBAL_SEED = 42  # Assumption A9 (contracts/assumptions.yaml)
DEFAULT_SEASON_LENGTH = 7


def get_global_seed(seed: int | None = None) -> int:
    """Resolve forecasting seed from explicit argument or ``GLOBAL_SEED`` env var (A9)."""
    if seed is not None:
        return int(seed)
    raw = os.environ.get("GLOBAL_SEED", "").strip()
    if not raw:
        return DEFAULT_GLOBAL_SEED
    return int(raw)


def _find_repo_root(start_path: Path | None = None) -> Path:
    """Walk upward to locate the repository root containing ``.git`` or ``reports``."""
    base = (start_path if start_path is not None else Path(__file__).resolve()).resolve()
    search = base if base.is_dir() else base.parent
    for candidate in (search, *search.parents):
        if (candidate / ".git").exists() or (candidate / "Makefile").is_file():
            return candidate
    # services/ml/pipelines/forecasting/baseline.py -> repo root (parents[4])
    return Path(__file__).resolve().parents[4]


def get_git_commit(repo_root: Path | None = None) -> str:
    """Return the current Git HEAD commit SHA by reading ``.git`` metadata (no shell call)."""
    root = repo_root.resolve() if repo_root is not None else _find_repo_root()
    dot_git = root / ".git"

    if dot_git.is_file():
        # Worktree or submodule: "gitdir: <path>"
        content = dot_git.read_text(encoding="utf-8").strip()
        if content.startswith("gitdir:"):
            git_dir = (root / content.split(":", 1)[1].strip()).resolve()
        else:
            return "unknown"
    elif dot_git.is_dir():
        git_dir = dot_git
    else:
        return "unknown"

    head_file = git_dir / "HEAD"
    if not head_file.is_file():
        return "unknown"

    head_text = head_file.read_text(encoding="utf-8").strip()
    if not head_text.startswith("ref:"):
        return head_text or "unknown"

    ref_name = head_text.split(":", 1)[1].strip()
    ref_file = git_dir / ref_name
    if ref_file.is_file():
        return ref_file.read_text(encoding="utf-8").strip()

    packed_refs = git_dir / "packed-refs"
    if packed_refs.is_file():
        for line in packed_refs.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("^"):
                continue
            parts = stripped.split(" ", 1)
            if len(parts) == 2 and parts[1].strip() == ref_name:
                return parts[0].strip()

    return "unknown"


def get_library_versions() -> dict[str, str]:
    """Collect pinned runtime and ML library versions for TR10 run records."""
    versions: dict[str, str] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }
    for optional_pkg in ("pyarrow", "lightgbm", "prophet", "scikit-learn", "scipy"):
        try:
            versions[optional_pkg] = importlib.metadata.version(optional_pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
    return versions


def hash_dataframe(df: pd.DataFrame) -> str:
    """Compute a deterministic SHA-256 hash of a DataFrame's canonical CSV representation."""
    sort_cols = [c for c in ("item_nbr", "date") if c in df.columns]
    canonical = df.sort_values(sort_cols, kind="mergesort") if sort_cols else df
    csv_bytes = canonical.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(csv_bytes).hexdigest()


def run_seasonal_naive_rolling(
    df: pd.DataFrame,
    *,
    split: str = "val",
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    season_length: int = DEFAULT_SEASON_LENGTH,
    allow_test_eval: bool = False,
) -> pd.DataFrame:
    """Run rolling-origin seasonal naive forecasts (thesis Eq 2.6, Section 3.7.1).

    For each origin ``T`` in the requested Table 3.9 split and each item,
    history strictly up to ``date <= T`` is passed to ``seasonal_naive_forecast``
    to predict ``T + 1 .. T + horizon``.
    """
    origins = get_split_rolling_origins(
        split,
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=allow_test_eval,
    )
    if not origins:
        msg = f"No rolling origins generated for split '{split}' with horizon={horizon}."
        raise ValueError(msg)

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    work["item_nbr"] = work["item_nbr"].astype(np.int64)
    work["unit_sales"] = pd.to_numeric(work["unit_sales"], errors="coerce").fillna(0.0)
    if "is_closed" not in work.columns:
        work["is_closed"] = False
    else:
        work["is_closed"] = work["is_closed"].astype(bool)

    items = sorted(int(item_id) for item_id in work["item_nbr"].unique().tolist())
    closed_by_date = work.groupby("date")["is_closed"].max().to_dict() if not work.empty else {}

    records: list[dict[str, Any]] = []
    for item_id in items:
        item_df = (
            work.loc[work["item_nbr"] == item_id, ["date", "unit_sales", "is_closed"]]
            .sort_values("date", kind="mergesort")
            .drop_duplicates(subset=["date"], keep="last")
            .set_index("date")
        )
        full_dates = pd.date_range(
            start=min(item_df.index.min(), origins[0] - pd.Timedelta(days=season_length)),
            end=max(item_df.index.max(), origins[-1] + pd.Timedelta(days=horizon)),
            freq="D",
        )
        sales_series = item_df["unit_sales"].reindex(full_dates, fill_value=0.0).astype(np.float64)

        for origin in origins:
            hist = sales_series.loc[:origin].to_numpy(dtype=np.float64)
            preds = seasonal_naive_forecast(
                hist,
                horizon=horizon,
                season_length=season_length,
            )
            for h in range(1, horizon + 1):
                target_date = origin + pd.Timedelta(days=h)
                y_true = float(sales_series.loc[target_date])
                is_closed = bool(closed_by_date.get(target_date, False))
                records.append(
                    {
                        "item_nbr": item_id,
                        "origin_date": origin.strftime("%Y-%m-%d"),
                        "target_date": target_date.strftime("%Y-%m-%d"),
                        "horizon": h,
                        "y_true": y_true,
                        "y_pred": float(preds[h - 1]),
                        "is_closed": is_closed,
                    }
                )

    return pd.DataFrame(records)


def _evaluate_horizon_bands(predictions_df: pd.DataFrame) -> dict[str, dict[str, float | int]]:
    """Compute thesis Section 3.7.1 horizon-band scores (days 1-7 and 8-14)."""
    bands: dict[str, dict[str, float | int]] = {}
    band_1_7 = predictions_df.loc[predictions_df["horizon"] <= 7]
    if not band_1_7.empty and not bool(band_1_7["is_closed"].all()):
        bands["horizon_1_7"] = evaluate_predictions(band_1_7)

    band_8_14 = predictions_df.loc[predictions_df["horizon"] >= 8]
    if not band_8_14.empty and not bool(band_8_14["is_closed"].all()):
        bands["horizon_8_14"] = evaluate_predictions(band_8_14)
    return bands


def run_baseline(
    df: pd.DataFrame,
    *,
    runs_dir: Path,
    predictions_dir: Path | None = None,
    data_path: Path | None = None,
    run_id: str | None = None,
    seed: int | None = None,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    season_length: int = DEFAULT_SEASON_LENGTH,
    repo_root: Path | None = None,
) -> tuple[dict[str, Any], Path]:
    """Run seasonal naive on validation and write a deterministic TR10 JSON run record.

    Always evaluates on the Table 3.9 validation period (2017-04-16..2017-06-15).
    """
    resolved_seed = get_global_seed(seed)
    random.seed(resolved_seed)
    np.random.seed(resolved_seed)

    resolved_run_id = (
        run_id if run_id is not None else f"e04_seasonal_naive_val_seed{resolved_seed}"
    )

    predictions_df = run_seasonal_naive_rolling(
        df,
        split="val",
        horizon=horizon,
        step_days=step_days,
        season_length=season_length,
        allow_test_eval=False,
    )

    overall = evaluate_predictions(predictions_df)
    bands = _evaluate_horizon_bands(predictions_df)
    val_start, val_end = get_split_bounds("val")
    origins = get_split_rolling_origins("val", horizon=horizon, step_days=step_days)

    data_hash = (
        sha256_file(data_path)
        if data_path is not None and data_path.is_file()
        else hash_dataframe(df)
    )

    predictions_csv_str: str | None = None
    if predictions_dir is not None:
        predictions_dir.mkdir(parents=True, exist_ok=True)
        predictions_csv = predictions_dir / f"{resolved_run_id}.csv"
        predictions_df.to_csv(predictions_csv, index=False)
        predictions_csv_str = str(predictions_csv)

    scores: dict[str, Any] = {
        "val_mae": overall["mae"],
        "val_rmse": overall["rmse"],
        "n_evaluated": overall["n_evaluated"],
        "n_closed_excluded": overall["n_closed_excluded"],
        **bands,
    }

    record: dict[str, Any] = {
        "run_id": resolved_run_id,
        "pipeline": "pipelines.forecasting.baseline",
        "model": "seasonal_naive",
        "split": "val",
        "seed": resolved_seed,
        "settings": {
            "season_length": season_length,
            "horizon": horizon,
            "step_days": step_days,
        },
        "date_ranges": {
            "train": [TRAIN_START.strftime("%Y-%m-%d"), TRAIN_END.strftime("%Y-%m-%d")],
            "val": [val_start.strftime("%Y-%m-%d"), val_end.strftime("%Y-%m-%d")],
            "origins": [origin.strftime("%Y-%m-%d") for origin in origins],
        },
        "scores": scores,
        "git_commit": get_git_commit(repo_root=repo_root),
        "library_versions": get_library_versions(),
        "data_hash": data_hash,
        "item_count": int(df["item_nbr"].nunique()),
        "predictions_csv": predictions_csv_str,
    }

    runs_dir.mkdir(parents=True, exist_ok=True)
    record_path = runs_dir / f"{resolved_run_id}.json"
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record, record_path


def _resolve_input_dataset(data_dir: Path, input_path: Path | None) -> Path:
    if input_path is not None:
        return input_path.expanduser().resolve()
    processed_dir = data_dir / "processed"
    parquet_path = processed_dir / DEFAULT_SUBSET_FILENAME
    if parquet_path.is_file():
        return parquet_path
    csv_path = parquet_path.with_suffix(".csv")
    if csv_path.is_file():
        return csv_path
    return parquet_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the seasonal naive (Eq 2.6, m=7) validation baseline and write a TR10 run record."
        ),
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Base data directory (defaults to DATA_DIR env var or services/ml/data).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help=(
            "Processed subset file (.parquet or .csv); "
            "defaults to DATA_DIR/processed/favorita_100.*"
        ),
    )
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=None,
        help="Directory for TR10 JSON run records (default: <repo_root>/reports/runs).",
    )
    parser.add_argument(
        "--predictions-dir",
        type=Path,
        default=None,
        help="Directory for raw forecast CSV outputs (default: <repo_root>/reports/forecast).",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        default=None,
        help="Optional deterministic run identifier.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed override (defaults to GLOBAL_SEED env var or 42).",
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=DEFAULT_HORIZON,
        help=f"Forecast horizon in days (default: {DEFAULT_HORIZON}).",
    )
    parser.add_argument(
        "--step-days",
        type=int,
        default=DEFAULT_STEP_DAYS,
        help=f"Days between rolling origins (default: {DEFAULT_STEP_DAYS}).",
    )
    parser.add_argument(
        "--season-length",
        type=int,
        default=DEFAULT_SEASON_LENGTH,
        help=f"Seasonal period m for Equation 2.6 (default: {DEFAULT_SEASON_LENGTH}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.baseline``."""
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

    runs_dir = (
        args.runs_dir.expanduser().resolve()
        if args.runs_dir is not None
        else repo_root / "reports" / "runs"
    )
    predictions_dir = (
        args.predictions_dir.expanduser().resolve()
        if args.predictions_dir is not None
        else repo_root / "reports" / "forecast"
    )

    df = read_dataframe(dataset_path)
    record, record_path = run_baseline(
        df,
        runs_dir=runs_dir,
        predictions_dir=predictions_dir,
        data_path=dataset_path,
        run_id=args.run_id,
        seed=args.seed,
        horizon=args.horizon,
        step_days=args.step_days,
        season_length=args.season_length,
        repo_root=repo_root,
    )

    scores = record["scores"]
    print(
        f"Validation baseline complete ({VAL_START.date()}..{VAL_END.date()}): "
        f"MAE={scores['val_mae']:.4f}, RMSE={scores['val_rmse']:.4f}, "
        f"evaluated={scores['n_evaluated']}, closed_excluded={scores['n_closed_excluded']}. "
        f"Run record: {record_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
