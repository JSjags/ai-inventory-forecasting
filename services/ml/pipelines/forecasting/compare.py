"""Model comparison, paired Wilcoxon signed-rank test, and winner selection.

Implements thesis Section 3.6.1, Section 3.7.1, and E05-S3:
- Compares Seasonal Naive, Prophet, and LightGBM on MAE (Eq 2.4), RMSE (Eq 2.5),
  horizon bands (days 1-7 and 8-14), and product family (when available).
- Performs the 2-sided paired Wilcoxon signed-rank test (alpha = 0.05) over
  per-item validation (or test) MAE against the seasonal naive baseline.
- Applies the thesis deployment rule (thesis 3.6.1, 3.9, ``docs/ML_PLAN.md`` §3):
  pick the model with the lowest MAE among candidates beating the baseline on
  **both** MAE and RMSE; if none beats the baseline on both, report that
  explicitly and select ``seasonal_naive``.
- Writes ``reports/forecast/validation_comparison.csv`` and JSON summary.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from pipelines.forecasting.baseline import _evaluate_horizon_bands, _find_repo_root
from pipelines.forecasting.metrics import evaluate_predictions, mae, rmse

DEFAULT_BASELINE_NAME = "seasonal_naive"
DEFAULT_ALPHA = 0.05


@dataclass(frozen=True, slots=True)
class WilcoxonResult:
    """Result of a two-sided paired Wilcoxon signed-rank test (thesis Section 3.7.1)."""

    statistic: float
    p_value: float
    significant: bool
    alpha: float
    n_pairs: int
    n_nonzero: int
    method: str


def _average_ranks(values: npt.NDArray[np.float64]) -> tuple[npt.NDArray[np.float64], list[int]]:
    """Compute 1-based midranks for positive values and return tie group sizes."""
    n = values.shape[0]
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    ranks = np.empty(n, dtype=np.float64)
    tie_counts: list[int] = []

    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        count = j - i
        if count > 1:
            tie_counts.append(count)
        avg_rank = 0.5 * ((i + 1) + j)
        ranks[order[i:j]] = avg_rank
        i = j

    return ranks, tie_counts


def _exact_wilcoxon_two_sided_pvalue(n: int, w_min: int) -> float:
    """Exact two-sided p-value for Wilcoxon signed-rank statistic ``W = min(R+, R-)``."""
    max_sum = n * (n + 1) // 2
    dp = [0] * (max_sum + 1)
    dp[0] = 1
    for rank in range(1, n + 1):
        for s in range(max_sum, rank - 1, -1):
            dp[s] += dp[s - rank]

    total = 1 << n
    tail_count = sum(dp[: w_min + 1])
    p_val = min(1.0, 2.0 * (tail_count / total))
    return float(p_val)


def wilcoxon_signed_rank_test(
    x: Sequence[float] | npt.NDArray[np.floating[Any]],
    y: Sequence[float] | npt.NDArray[np.floating[Any]],
    *,
    alpha: float = DEFAULT_ALPHA,
) -> WilcoxonResult:
    """Run a 2-sided paired Wilcoxon signed-rank test on paired errors ``x`` vs ``y``.

    Uses ``scipy.stats.wilcoxon`` when SciPy is installed, and an exact
    pure-Python/NumPy implementation (exact DP for ``n <= 20`` without ties,
    tie- and continuity-corrected normal approximation otherwise) when SciPy is
    not installed.
    """
    arr_x = np.asarray(x, dtype=np.float64)
    arr_y = np.asarray(y, dtype=np.float64)
    if arr_x.ndim != 1 or arr_y.ndim != 1:
        msg = "Wilcoxon inputs must be 1-dimensional sequences."
        raise ValueError(msg)
    if arr_x.shape[0] != arr_y.shape[0]:
        msg = f"Length mismatch: x has {arr_x.shape[0]}, y has {arr_y.shape[0]}."
        raise ValueError(msg)
    if arr_x.shape[0] == 0:
        msg = "Cannot run Wilcoxon signed-rank test on empty inputs."
        raise ValueError(msg)

    diffs = arr_x - arr_y
    nonzero = diffs[diffs != 0.0]
    n_pairs = int(arr_x.shape[0])
    n_nonzero = int(nonzero.shape[0])

    if n_nonzero == 0:
        return WilcoxonResult(
            statistic=0.0,
            p_value=1.0,
            significant=False,
            alpha=float(alpha),
            n_pairs=n_pairs,
            n_nonzero=0,
            method="zero_diff",
        )

    try:
        from scipy.stats import (  # type: ignore[import-untyped]
            wilcoxon as scipy_wilcoxon,
        )

        res = scipy_wilcoxon(arr_x, arr_y, zero_method="wilcox", alternative="two-sided")
        stat = float(res.statistic)
        p_val = float(res.pvalue)
        return WilcoxonResult(
            statistic=stat,
            p_value=p_val,
            significant=bool(p_val < alpha),
            alpha=float(alpha),
            n_pairs=n_pairs,
            n_nonzero=n_nonzero,
            method="scipy",
        )
    except ImportError:
        pass

    abs_d = np.abs(nonzero)
    ranks, tie_counts = _average_ranks(abs_d)
    r_plus = float(np.sum(ranks[nonzero > 0.0]))
    r_minus = float(np.sum(ranks[nonzero < 0.0]))
    w_stat = min(r_plus, r_minus)

    if not tie_counts and n_nonzero <= 20:
        p_val = _exact_wilcoxon_two_sided_pvalue(n_nonzero, int(round(w_stat)))
        method = "exact"
    else:
        mean = n_nonzero * (n_nonzero + 1) / 4.0
        tie_term = sum(t * t * t - t for t in tie_counts) / 48.0
        var = (n_nonzero * (n_nonzero + 1) * (2 * n_nonzero + 1)) / 24.0 - tie_term
        if var <= 0.0:
            p_val = 1.0
        else:
            diff_mean = abs(w_stat - mean)
            z = max(0.0, diff_mean - 0.5) / math.sqrt(var)
            p_val = min(1.0, max(0.0, math.erfc(z / math.sqrt(2.0))))
        method = "asymptotic"

    return WilcoxonResult(
        statistic=float(w_stat),
        p_value=float(p_val),
        significant=bool(p_val < alpha),
        alpha=float(alpha),
        n_pairs=n_pairs,
        n_nonzero=n_nonzero,
        method=method,
    )


def compute_per_item_errors(
    predictions_df: pd.DataFrame,
    *,
    item_col: str = "item_nbr",
    actual_col: str = "y_true",
    pred_col: str = "y_pred",
    closed_col: str | None = "is_closed",
) -> pd.DataFrame:
    """Compute per-item MAE (Eq 2.4) and RMSE (Eq 2.5) excluding closed days."""
    rows: list[dict[str, Any]] = []
    for _item_id, group in predictions_df.groupby(item_col, sort=True):
        closed_mask = (
            group[closed_col].astype(bool)
            if (closed_col is not None and closed_col in group.columns)
            else None
        )
        if closed_mask is not None and bool(closed_mask.all()):
            continue
        rows.append(
            {
                "item_nbr": int(group[item_col].iloc[0]),
                "mae": mae(group[actual_col], group[pred_col], is_closed=closed_mask),
                "rmse": rmse(group[actual_col], group[pred_col], is_closed=closed_mask),
            }
        )
    return pd.DataFrame(rows).sort_values("item_nbr", kind="mergesort").reset_index(drop=True)


def evaluate_by_family(predictions_df: pd.DataFrame) -> dict[str, dict[str, float | int]]:
    """Compute thesis Section 3.7.1 MAE/RMSE breakdown by product family when present."""
    if "family" not in predictions_df.columns:
        return {}
    by_family: dict[str, dict[str, float | int]] = {}
    for family_name, group in predictions_df.groupby("family", sort=True):
        if "is_closed" in group.columns and bool(group["is_closed"].astype(bool).all()):
            continue
        by_family[str(family_name)] = evaluate_predictions(group)
    return by_family


def compare_models(
    predictions_by_model: Mapping[str, pd.DataFrame],
    *,
    baseline_name: str = DEFAULT_BASELINE_NAME,
    timings_by_model: Mapping[str, Mapping[str, float]] | None = None,
    alpha: float = DEFAULT_ALPHA,
    output_dir: Path | None = None,
    prefix: str = "validation_comparison",
) -> dict[str, Any]:
    """Compare candidate forecasting models on MAE, RMSE, and paired Wilcoxon test.

    Implements thesis Section 3.6.1, 3.7.1, and 3.9:
    - Evaluates overall MAE/RMSE (closed days excluded), horizon bands (1-7, 8-14),
      and product family metrics when present.
    - Runs 2-sided paired Wilcoxon signed-rank test on per-item MAE against
      ``baseline_name`` at significance level ``alpha = 0.05``.
    - Picks the winner with the lowest MAE among models beating the baseline on
      **both** MAE and RMSE; falls back to ``baseline_name`` if none qualifies.
    - When ``output_dir`` is provided, writes ``<prefix>.csv`` and ``<prefix>.json``.
    """
    if not predictions_by_model:
        msg = "predictions_by_model must contain at least one model."
        raise ValueError(msg)
    if baseline_name not in predictions_by_model:
        msg = f"Baseline model '{baseline_name}' not found in predictions_by_model."
        raise ValueError(msg)

    baseline_overall = evaluate_predictions(predictions_by_model[baseline_name])
    baseline_mae = float(baseline_overall["mae"])
    baseline_rmse = float(baseline_overall["rmse"])
    baseline_per_item = compute_per_item_errors(predictions_by_model[baseline_name]).set_index(
        "item_nbr"
    )

    summary_rows: list[dict[str, Any]] = []
    details_by_model: dict[str, dict[str, Any]] = {}

    for model_name in sorted(predictions_by_model.keys()):
        pred_df = predictions_by_model[model_name]
        overall = evaluate_predictions(pred_df)
        model_mae = float(overall["mae"])
        model_rmse = float(overall["rmse"])
        bands = _evaluate_horizon_bands(pred_df) if "horizon" in pred_df.columns else {}
        families = evaluate_by_family(pred_df)

        beats_mae = model_mae < baseline_mae
        beats_rmse = model_rmse < baseline_rmse
        beats_both = (model_name != baseline_name) and beats_mae and beats_rmse

        wilcoxon_info: dict[str, Any] | None = None
        if model_name != baseline_name:
            cand_per_item = compute_per_item_errors(pred_df).set_index("item_nbr")
            shared_items = sorted(baseline_per_item.index.intersection(cand_per_item.index))
            if shared_items:
                w_res = wilcoxon_signed_rank_test(
                    cand_per_item.loc[shared_items, "mae"].to_numpy(dtype=np.float64),
                    baseline_per_item.loc[shared_items, "mae"].to_numpy(dtype=np.float64),
                    alpha=alpha,
                )
                wilcoxon_info = asdict(w_res)

        timing = dict(timings_by_model.get(model_name, {})) if timings_by_model else {}

        row: dict[str, Any] = {
            "model": model_name,
            "mae": model_mae,
            "rmse": model_rmse,
            "n_evaluated": int(overall["n_evaluated"]),
            "n_closed_excluded": int(overall["n_closed_excluded"]),
            "mae_vs_baseline_pct": (
                ((model_mae - baseline_mae) / baseline_mae) * 100.0 if baseline_mae > 0 else 0.0
            ),
            "rmse_vs_baseline_pct": (
                ((model_rmse - baseline_rmse) / baseline_rmse) * 100.0 if baseline_rmse > 0 else 0.0
            ),
            "beats_baseline_both": beats_both,
            "wilcoxon_statistic": (
                wilcoxon_info["statistic"] if wilcoxon_info is not None else None
            ),
            "wilcoxon_p_value": wilcoxon_info["p_value"] if wilcoxon_info is not None else None,
            "wilcoxon_significant": (
                wilcoxon_info["significant"] if wilcoxon_info is not None else None
            ),
            "train_seconds": timing.get("train_seconds"),
            "infer_seconds": timing.get("infer_seconds"),
        }
        summary_rows.append(row)
        details_by_model[model_name] = {
            **row,
            "horizon_bands": bands,
            "by_family": families,
            "wilcoxon": wilcoxon_info,
        }

    # Rank models by (MAE, RMSE, name) deterministically
    summary_rows.sort(key=lambda r: (float(r["mae"]), float(r["rmse"]), str(r["model"])))
    for rank_idx, row in enumerate(summary_rows, start=1):
        row["rank"] = rank_idx
        details_by_model[str(row["model"])]["rank"] = rank_idx

    # Thesis winner rule: lowest MAE among candidates beating baseline on BOTH MAE and RMSE
    eligible = [r for r in summary_rows if bool(r["beats_baseline_both"])]
    if eligible:
        winner = str(eligible[0]["model"])
        winner_reason = (
            f"{winner} achieved the lowest MAE ({eligible[0]['mae']:.4f}) while beating "
            f"{baseline_name} on both MAE and RMSE."
        )
        beats_baseline = True
    else:
        winner = baseline_name
        winner_reason = (
            f"No candidate model beat {baseline_name} on both MAE and RMSE; "
            f"per thesis Section 3.9, {baseline_name} is selected."
        )
        beats_baseline = False

    result: dict[str, Any] = {
        "baseline": baseline_name,
        "alpha": float(alpha),
        "winner": winner,
        "winner_beats_baseline": beats_baseline,
        "winner_reason": winner_reason,
        "ranking": summary_rows,
        "models": details_by_model,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        csv_path = output_dir / f"{prefix}.csv"
        json_path = output_dir / f"{prefix}.json"
        pd.DataFrame(summary_rows).to_csv(csv_path, index=False)
        json_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result["csv_path"] = str(csv_path)
        result["json_path"] = str(json_path)

    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare Seasonal Naive, Prophet, and LightGBM validation predictions "
            "with paired Wilcoxon signed-rank test (E05-S3)."
        )
    )
    parser.add_argument("--baseline-csv", type=Path, required=True)
    parser.add_argument("--lgbm-csv", type=Path, default=None)
    parser.add_argument("--prophet-csv", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.compare``."""
    args = _build_parser().parse_args(argv)
    repo_root = _find_repo_root()
    output_dir = (
        args.output_dir.expanduser().resolve()
        if args.output_dir is not None
        else repo_root / "reports" / "forecast"
    )

    preds: dict[str, pd.DataFrame] = {
        DEFAULT_BASELINE_NAME: pd.read_csv(args.baseline_csv),
    }
    if args.lgbm_csv is not None and args.lgbm_csv.is_file():
        preds["lightgbm"] = pd.read_csv(args.lgbm_csv)
    if args.prophet_csv is not None and args.prophet_csv.is_file():
        preds["prophet"] = pd.read_csv(args.prophet_csv)

    summary = compare_models(preds, alpha=args.alpha, output_dir=output_dir)
    print(f"Winner: {summary['winner']} — {summary['winner_reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
