"""Forecasting accuracy metrics and seasonal naive baseline.

Implements thesis Equations 2.4 (MAE), 2.5 (RMSE), and 2.6 (seasonal naive)
with closed-day exclusion per thesis Sections 3.5.2 and 3.7.1.
All functions are pure and rely only on NumPy and pandas.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

type ArrayLike = (
    Sequence[float] | npt.NDArray[np.floating[Any]] | npt.NDArray[np.integer[Any]] | pd.Series[Any]
)
type MaskLike = Sequence[bool] | npt.NDArray[np.bool_] | pd.Series[Any]


def _prepare_eval_arrays(
    y_true: ArrayLike,
    y_pred: ArrayLike,
    is_closed: MaskLike | None = None,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """Validate shapes and filter out closed store days (thesis Section 3.5.2)."""
    actual = np.asarray(y_true, dtype=np.float64)
    predicted = np.asarray(y_pred, dtype=np.float64)

    if actual.ndim != 1 or predicted.ndim != 1:
        msg = "y_true and y_pred must be 1-dimensional sequences."
        raise ValueError(msg)
    if actual.shape[0] != predicted.shape[0]:
        msg = f"Length mismatch: y_true has {actual.shape[0]}, y_pred has {predicted.shape[0]}."
        raise ValueError(msg)
    if actual.shape[0] == 0:
        msg = "Cannot compute metrics on empty arrays."
        raise ValueError(msg)

    if is_closed is not None:
        closed_mask = np.asarray(is_closed, dtype=np.bool_)
        if closed_mask.ndim != 1 or closed_mask.shape[0] != actual.shape[0]:
            msg = "is_closed must be a 1-dimensional boolean sequence matching y_true length."
            raise ValueError(msg)
        open_mask = ~closed_mask
        actual = actual[open_mask]
        predicted = predicted[open_mask]

    if actual.shape[0] == 0:
        msg = "No open days remain after excluding closed days."
        raise ValueError(msg)

    return actual, predicted


def mae(
    y_true: ArrayLike,
    y_pred: ArrayLike,
    is_closed: MaskLike | None = None,
) -> float:
    """Compute Mean Absolute Error (thesis Equation 2.4).

    Equation 2.4::

        MAE = (1 / N) * sum_{i=1}^{N} |y_i - y_hat_i|

    When ``is_closed`` is supplied, store-closed days (thesis Section 3.5.2,
    ``transactions == 0``) are excluded from the numerator and denominator ``N``.
    """
    actual, predicted = _prepare_eval_arrays(y_true, y_pred, is_closed=is_closed)
    return float(np.mean(np.abs(actual - predicted)))


def rmse(
    y_true: ArrayLike,
    y_pred: ArrayLike,
    is_closed: MaskLike | None = None,
) -> float:
    """Compute Root Mean Squared Error (thesis Equation 2.5).

    Equation 2.5::

        RMSE = sqrt((1 / N) * sum_{i=1}^{N} (y_i - y_hat_i)^2)

    When ``is_closed`` is supplied, store-closed days (thesis Section 3.5.2,
    ``transactions == 0``) are excluded from the numerator and denominator ``N``.
    """
    actual, predicted = _prepare_eval_arrays(y_true, y_pred, is_closed=is_closed)
    return float(np.sqrt(np.mean(np.square(actual - predicted))))


def seasonal_naive_forecast(
    history: ArrayLike,
    horizon: int = 14,
    season_length: int = 7,
) -> npt.NDArray[np.float64]:
    """Generate a seasonal naive multi-step forecast (thesis Equation 2.6).

    Equation 2.6::

        y_hat(T + h) = y(T + h - m * (k + 1)),  where k = floor((h - 1) / m)

    With default weekly seasonality ``m = 7`` and ``horizon = 14``, days 1..7
    copy the last 7 observed values ``history[-7:]`` and days 8..14 repeat that
    same 7-day cycle.

    Parameters
    ----------
    history:
        Chronologically ordered actual observations ending at forecast origin ``T``.
        Must contain at least ``season_length`` values.
    horizon:
        Number of future steps ``h = 1..horizon`` to forecast.
    season_length:
        Seasonal period ``m`` (default 7 for daily retail demand).
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}."
        raise ValueError(msg)
    if season_length < 1:
        msg = f"season_length must be >= 1, got {season_length}."
        raise ValueError(msg)

    series = np.asarray(history, dtype=np.float64)
    if series.ndim != 1:
        msg = "history must be 1-dimensional."
        raise ValueError(msg)
    n_obs = series.shape[0]
    if n_obs < season_length:
        msg = (
            f"history length ({n_obs}) must be at least season_length ({season_length}) "
            "to evaluate Equation 2.6."
        )
        raise ValueError(msg)

    forecasts = np.empty(horizon, dtype=np.float64)
    for h in range(1, horizon + 1):
        k = (h - 1) // season_length
        # 1-indexed origin is T = n_obs; 0-indexed position of T + h - m*(k+1) is:
        idx = (n_obs - 1) + h - season_length * (k + 1)
        forecasts[h - 1] = series[idx]
    return forecasts


def evaluate_predictions(
    predictions_df: pd.DataFrame,
    *,
    actual_col: str = "y_true",
    pred_col: str = "y_pred",
    closed_col: str | None = "is_closed",
) -> dict[str, float | int]:
    """Evaluate MAE (Eq 2.4) and RMSE (Eq 2.5) on a predictions DataFrame.

    Excludes closed days when ``closed_col`` is present in ``predictions_df``.
    """
    closed_mask: MaskLike | None = None
    n_closed = 0
    if closed_col is not None and closed_col in predictions_df.columns:
        closed_series = predictions_df[closed_col].astype(bool)
        closed_mask = closed_series
        n_closed = int(closed_series.sum())

    y_true = predictions_df[actual_col].to_numpy(dtype=np.float64)
    y_pred = predictions_df[pred_col].to_numpy(dtype=np.float64)
    n_evaluated = int(len(predictions_df) - n_closed)

    return {
        "mae": mae(y_true, y_pred, is_closed=closed_mask),
        "rmse": rmse(y_true, y_pred, is_closed=closed_mask),
        "n_evaluated": n_evaluated,
        "n_closed_excluded": n_closed,
    }
