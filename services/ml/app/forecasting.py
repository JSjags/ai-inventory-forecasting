"""Cold-start aware daily demand forecasting for the FastAPI serving layer.

Implements thesis Section 3.6.1 cold-start stage selection, Equation 2.6
seasonal naive forecasting (m = 7), zero-sales gap filling (Section 3.5.2),
and optional manifest-driven model dispatch from ``MODELS_DIR/forecast/`` (TR9).

Serving code in ``app/`` never imports training-only code from ``pipelines/``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from app.config import settings
from app.schemas import (
    ForecastMethod,
    ForecastRequest,
    ForecastResponse,
    ProductForecast,
    SalesSeries,
)

SEASON_LENGTH = 7
LIMITED_HISTORY_DAYS = 14
MODEL_STAGE_MIN_DAYS = 56  # 8 weeks (thesis Section 3.6.1, docs/ARCHITECTURE.md §9)
DEFAULT_MODEL_VERSION = "seasonal_naive-v1"

ModelPredictor = Callable[[Sequence[float], int], list[float]]


@dataclass(frozen=True, slots=True)
class LoadedForecastModel:
    """Metadata and predictor hook for a packaged forecast model artifact (TR9)."""

    version: str
    method: ForecastMethod
    predict: ModelPredictor


def zero_fill_series(dates: Sequence[date], units: Sequence[float]) -> list[float]:
    """Build a contiguous daily sales series, filling missing calendar days with ``0.0``.

    Thesis Section 3.5.2 / ``docs/RESTOCK_LOGIC.md`` §4:
    Zero-sales days are real ``0.0`` observations (never dropped as missing),
    and negative values (returns) are clamped to ``0.0``. Duplicate dates are
    summed before clamping.
    """
    if len(dates) != len(units):
        msg = f"dates length ({len(dates)}) must match units length ({len(units)})"
        raise ValueError(msg)
    if not dates:
        return []

    totals_by_date: dict[date, float] = {}
    for dt, qty in zip(dates, units, strict=True):
        totals_by_date[dt] = totals_by_date.get(dt, 0.0) + float(qty)

    first_day = min(totals_by_date)
    last_day = max(totals_by_date)
    span_days = (last_day - first_day).days + 1

    dense: list[float] = []
    for offset in range(span_days):
        day = first_day + timedelta(days=offset)
        dense.append(max(0.0, totals_by_date.get(day, 0.0)))
    return dense


def seasonal_naive_values(
    history: Sequence[float],
    horizon: int,
    *,
    season_length: int = SEASON_LENGTH,
) -> list[float]:
    """Generate a multi-step seasonal naive forecast (thesis Equation 2.6).

    Equation 2.6::

        y_hat(T + h) = y(T + h - m * (k + 1)),  where k = floor((h - 1) / m)

    Outputs are clamped to ``>= 0.0``.
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}"
        raise ValueError(msg)
    if season_length < 1:
        msg = f"season_length must be >= 1, got {season_length}"
        raise ValueError(msg)
    n_obs = len(history)
    if n_obs < season_length:
        msg = f"history length ({n_obs}) must be at least season_length ({season_length})"
        raise ValueError(msg)

    out: list[float] = []
    for h in range(1, horizon + 1):
        k = (h - 1) // season_length
        idx = (n_obs - 1) + h - season_length * (k + 1)
        out.append(max(0.0, float(history[idx])))
    return out


def resolve_models_dir(models_dir: Path | str | None = None) -> Path:
    """Resolve the model artifact root from explicit argument, ``MODELS_DIR``, or config."""
    if models_dir is not None:
        return Path(models_dir).expanduser()
    env_override = os.environ.get("MODELS_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    return Path(settings.models_dir).expanduser()


def discover_forecast_manifest(models_dir: Path | str | None = None) -> dict[str, Any] | None:
    """Discover the latest ``manifest.json`` under ``<models_dir>/forecast/`` (TR9).

    Returns ``None`` when no trained forecast artifact manifest has been staged.
    """
    forecast_root = resolve_models_dir(models_dir) / "forecast"
    if not forecast_root.is_dir():
        return None

    candidates = sorted(
        (p for p in forecast_root.iterdir() if p.is_dir() and (p / "manifest.json").is_file()),
        key=lambda p: p.name,
    )
    if not candidates:
        return None

    manifest_path = candidates[-1] / "manifest.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return None
    return raw


def get_loaded_forecast_model_version(models_dir: Path | str | None = None) -> str | None:
    """Return the version string from a staged forecast manifest, or ``None`` if none exists."""
    manifest = discover_forecast_manifest(models_dir)
    if manifest is None:
        return None
    version = manifest.get("version")
    return str(version) if isinstance(version, str) and version.strip() else None


def forecast_product(
    series: SalesSeries,
    horizon: int,
    *,
    trained_model: LoadedForecastModel | None = None,
) -> ProductForecast:
    """Forecast daily demand for one product using thesis Section 3.6.1 cold-start rules.

    Stage boundaries (``docs/ARCHITECTURE.md`` §9, ``docs/RESTOCK_LOGIC.md`` §4):
    - No recorded sales yet (empty series, or all-zero series under 14 days with
      positive ``expected_weekly_sales``): flat ``expected_weekly_sales / 7``
      with ``method="expected_weekly"`` and ``limited_history=True``.
    - No recorded sales and no ``expected_weekly_sales``: ``[0.0] * horizon``
      with ``method="average_to_date"`` and ``limited_history=True``.
    - 1 to 6 days of history: daily mean of zero-filled sales with
      ``method="average_to_date"`` and ``limited_history=True``.
    - 7 to 55 days of history (1 to 8 weeks): seasonal naive (Eq 2.6, m=7) with
      ``method="seasonal_naive"`` and ``limited_history=(n_days < 14)``.
    - 56+ days of history (8+ weeks): dispatches to ``trained_model`` when
      loaded from ``MODELS_DIR``, otherwise falls back to ``seasonal_naive``,
      with ``limited_history=False``.
    """
    dense = zero_fill_series(series.dates, series.units)
    n_days = len(dense)
    has_positive_sale = any(v > 0.0 for v in dense)
    expected_weekly = series.expected_weekly_sales

    # Stage 1: before first recorded sale (day 0 or zero-only early history).
    if n_days == 0 or (
        not has_positive_sale
        and n_days < LIMITED_HISTORY_DAYS
        and expected_weekly is not None
        and expected_weekly > 0.0
    ):
        if expected_weekly is not None and expected_weekly > 0.0:
            daily_rate = float(expected_weekly) / 7.0
            return ProductForecast(
                product_id=series.product_id,
                values=[daily_rate] * horizon,
                method="expected_weekly",
                limited_history=True,
            )
        return ProductForecast(
            product_id=series.product_id,
            values=[0.0] * horizon,
            method="average_to_date",
            limited_history=True,
        )

    # Stage 2: first sale recorded, under 1 full week (< 7 days).
    if n_days < SEASON_LENGTH:
        mean_daily = max(0.0, sum(dense) / float(n_days))
        return ProductForecast(
            product_id=series.product_id,
            values=[mean_daily] * horizon,
            method="average_to_date",
            limited_history=True,
        )

    # Stage 4: 8+ weeks (>= 56 days) with a loaded model artifact.
    if n_days >= MODEL_STAGE_MIN_DAYS and trained_model is not None:
        predicted = [max(0.0, float(v)) for v in trained_model.predict(dense, horizon)]
        return ProductForecast(
            product_id=series.product_id,
            values=predicted,
            method=trained_model.method,
            limited_history=False,
        )

    # Stage 3 (and Stage 4 fallback when no trained model artifact is loaded): Eq 2.6.
    values = seasonal_naive_values(dense, horizon=horizon, season_length=SEASON_LENGTH)
    return ProductForecast(
        product_id=series.product_id,
        values=values,
        method="seasonal_naive",
        limited_history=n_days < LIMITED_HISTORY_DAYS,
    )


def forecast_batch(
    payload: ForecastRequest,
    *,
    trained_model: LoadedForecastModel | None = None,
    models_dir: Path | str | None = None,
) -> ForecastResponse:
    """Produce ordered daily forecasts for every product in a ``ForecastRequest``."""
    forecasts = [
        forecast_product(item, payload.horizon, trained_model=trained_model)
        for item in payload.series
    ]
    if trained_model is not None:
        model_version = trained_model.version
    else:
        discovered = get_loaded_forecast_model_version(models_dir)
        model_version = discovered if discovered is not None else DEFAULT_MODEL_VERSION

    return ForecastResponse(
        model_version=model_version,
        forecasts=forecasts,
    )
