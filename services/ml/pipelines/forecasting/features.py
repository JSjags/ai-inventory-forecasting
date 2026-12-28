"""Leakage-safe feature builder for global tabular demand forecasting.

Implements thesis Section 3.5.4 feature engineering for LightGBM and tabular
forecasting models (``docs/ML_PLAN.md`` Section 3, E05-S1).

Core invariant (strict no-leakage):
    For every target row ``(item_nbr, target_date=t)`` predicted at forecast
    horizon ``h >= 1`` from origin ``origin_date = t - h``, every sales-derived
    feature (``lag_1``, ``lag_7``, ``lag_14``, ``lag_28``, ``roll_mean_7``,
    ``roll_std_7``, ``roll_mean_14``, ``roll_std_14``, ``roll_mean_28``,
    ``roll_std_28``, ``item_train_mean_sales``) is computed strictly from
    observations with ``date <= t - h < t``. Mutating ``unit_sales`` at ``t``
    or any ``t + k`` (``k >= 0``) cannot affect any feature for target ``t``.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import pandas as pd

from pipelines.forecasting.make_subset import is_pay_day
from pipelines.forecasting.splits import (
    DEFAULT_HORIZON,
    LAG_DAYS,
    MAX_DAYS_TO_HOLIDAY,
    PROMO_HISTORY_DAYS,
    ROLLING_WINDOWS,
    TEST_START,
    TRAIN_END,
    extract_observed_holiday_dates,
    get_split_bounds,
)

TABULAR_FEATURE_COLUMNS: tuple[str, ...] = (
    # Strictly-past sales lags (relative to origin = target_date - horizon)
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    # Strictly-past rolling statistics up to origin
    "roll_mean_7",
    "roll_std_7",
    "roll_mean_14",
    "roll_std_14",
    "roll_mean_28",
    "roll_std_28",
    # Target-day calendar features (known in advance)
    "day_of_week",
    "day_of_month",
    "month",
    "week_of_year",
    "is_weekend",
    "is_payday",
    # Exogenous scheduled promotion & holiday features
    "onpromotion",
    "promo_days_last_14",
    "is_holiday",
    "days_to_next_holiday",
    # Item identifiers & static attributes
    "item_nbr",
    "family",
    "perishable",
    "item_train_mean_sales",
    # Forecast horizon h = 1..H
    "horizon",
)

CATEGORICAL_FEATURE_COLUMNS: tuple[str, ...] = ("item_nbr", "family")


def _compute_holiday_arrays(
    dates: pd.DatetimeIndex,
    observed_holidays: npt.NDArray[np.datetime64],
) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64]]:
    """Compute ``is_holiday`` and ``days_to_next_holiday`` for ``dates``."""
    n = len(dates)
    if observed_holidays.size == 0:
        return (
            np.zeros(n, dtype=np.int64),
            np.full(n, MAX_DAYS_TO_HOLIDAY, dtype=np.int64),
        )

    date_days = np.asarray(dates, dtype="datetime64[D]")
    idx = np.searchsorted(observed_holidays, date_days, side="left")

    is_hol = np.zeros(n, dtype=np.int64)
    days_to_next = np.full(n, MAX_DAYS_TO_HOLIDAY, dtype=np.int64)
    has_next = idx < observed_holidays.size
    if np.any(has_next):
        deltas = (observed_holidays[idx[has_next]] - date_days[has_next]).astype(np.int64)
        days_to_next[has_next] = np.minimum(deltas, MAX_DAYS_TO_HOLIDAY)
        is_hol[has_next] = (deltas == 0).astype(np.int64)

    return is_hol, days_to_next


def _prepare_base_panel(df: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize columns of a daily item sales panel."""
    required = {"date", "item_nbr", "unit_sales"}
    missing = required - set(df.columns)
    if missing:
        msg = f"Input DataFrame missing required columns: {sorted(missing)}"
        raise ValueError(msg)

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    work["item_nbr"] = work["item_nbr"].astype(np.int64)
    work["unit_sales"] = pd.to_numeric(work["unit_sales"], errors="coerce").fillna(0.0)
    if "onpromotion" in work.columns:
        work["onpromotion"] = (
            work["onpromotion"]
            .map(lambda v: 1 if str(v).strip().lower() in {"1", "true", "yes"} else 0)
            .astype(np.int64)
        )
    else:
        work["onpromotion"] = np.int64(0)

    if "family" not in work.columns:
        work["family"] = "UNKNOWN"
    else:
        work["family"] = work["family"].fillna("UNKNOWN").astype(str)

    if "perishable" not in work.columns:
        work["perishable"] = np.int64(0)
    else:
        work["perishable"] = (
            pd.to_numeric(work["perishable"], errors="coerce").fillna(0).astype(np.int64)
        )

    if "is_closed" not in work.columns:
        work["is_closed"] = False
    else:
        work["is_closed"] = work["is_closed"].astype(bool)

    return work


def _apply_categorical_dtypes(
    frame: pd.DataFrame,
    *,
    item_categories: Sequence[int] | None = None,
    family_categories: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Cast ``item_nbr`` and ``family`` to deterministic pandas Categorical dtypes."""
    out = frame.copy()
    item_cats = (
        list(item_categories)
        if item_categories is not None
        else sorted(int(v) for v in out["item_nbr"].dropna().unique().tolist())
    )
    fam_cats = (
        list(family_categories)
        if family_categories is not None
        else sorted(str(v) for v in out["family"].dropna().unique().tolist())
    )
    out["item_nbr"] = pd.Categorical(out["item_nbr"].astype(np.int64), categories=item_cats)
    out["family"] = pd.Categorical(out["family"].astype(str), categories=fam_cats)
    return out


def build_tabular_features(
    df: pd.DataFrame,
    *,
    horizon: int = 1,
    holidays_df: pd.DataFrame | None = None,
    train_end: pd.Timestamp | str = TRAIN_END,
    include_target: bool = True,
    allow_test_eval: bool = False,
    item_categories: Sequence[int] | None = None,
    family_categories: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Build leakage-safe tabular features for every ``(item_nbr, target_date)`` at horizon ``h``.

    For each target date ``t`` and horizon ``h >= 1``, the forecast origin is
    ``origin_date = t - h``. Every lag and rolling feature is shifted by at
    least ``h`` days relative to ``t`` so no sales at or after ``t`` are ever
    inspected:
    - ``lag_1`` = sales at ``t - h`` (for ``h = 1``, sales at ``t - 1``)
    - ``lag_7`` = sales at ``t - h - 6`` (for ``h = 1``, sales at ``t - 7``)
    - ``lag_14`` = sales at ``t - h - 13`` (for ``h = 1``, sales at ``t - 14``)
    - ``lag_28`` = sales at ``t - h - 27`` (for ``h = 1``, sales at ``t - 28``)
    - ``roll_mean_w`` / ``roll_std_w`` = mean/std over ``w`` days ending at
      ``origin_date = t - h`` (inclusive), strictly ``< t``.
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}."
        raise ValueError(msg)

    work = _prepare_base_panel(df)
    if work.empty:
        msg = "Cannot build features from an empty DataFrame."
        raise ValueError(msg)

    max_date = pd.Timestamp(work["date"].max()).normalize()
    if max_date >= TEST_START and not allow_test_eval:
        # Guard only when test rows are present and caller didn't authorize test eval.
        # Filter to pre-test dates or raise via get_split_bounds for consistency.
        get_split_bounds("test", allow_test_eval=False)

    items = sorted(int(v) for v in work["item_nbr"].unique().tolist())
    min_date = pd.Timestamp(work["date"].min()).normalize()
    full_dates = pd.date_range(start=min_date, end=max_date, freq="D")

    # Build dense [date x item_nbr] matrices for vectorized leakage-free shifts
    sales_pivot = (
        work.pivot_table(index="date", columns="item_nbr", values="unit_sales", aggfunc="sum")
        .reindex(index=full_dates, columns=items, fill_value=0.0)
        .fillna(0.0)
        .astype(np.float64)
    )
    promo_pivot = (
        work.pivot_table(index="date", columns="item_nbr", values="onpromotion", aggfunc="max")
        .reindex(index=full_dates, columns=items, fill_value=0)
        .fillna(0)
        .astype(np.int64)
    )

    # Shift sales by `horizon` so value at target row `t` comes strictly from `t - horizon < t`.
    origin_sales = sales_pivot.shift(horizon)

    # Compute lags strictly from origin_sales (sales at t - horizon - (lag - 1)).
    # For h = 1: lag_1 -> t - 1, lag_7 -> t - 7, lag_14 -> t - 14, lag_28 -> t - 28.
    # For h > 1: lag_1 -> t - h, lag_7 -> t - h - 6, etc. (never inspects >= t).
    lag_frames: dict[str, pd.DataFrame] = {}
    for lag in LAG_DAYS:
        extra_shift = lag - 1
        lag_frames[f"lag_{lag}"] = origin_sales.shift(extra_shift).fillna(0.0)

    # Rolling mean and std strictly up to origin (ending at t - horizon)
    roll_frames: dict[str, pd.DataFrame] = {}
    for window in ROLLING_WINDOWS:
        rolled = origin_sales.rolling(window=window, min_periods=1)
        roll_frames[f"roll_mean_{window}"] = rolled.mean().fillna(0.0)
        roll_frames[f"roll_std_{window}"] = rolled.std(ddof=0).fillna(0.0)

    # Promo days in the 14 days strictly prior to origin: [origin - 14 .. origin - 1]
    promo_before_origin = promo_pivot.shift(horizon + 1)
    promo_last_14 = (
        promo_before_origin.rolling(window=PROMO_HISTORY_DAYS, min_periods=1)
        .sum()
        .fillna(0.0)
        .astype(np.int64)
    )

    # Item train mean computed strictly on dates <= train_end AND strictly before target_date.
    # Using expanding mean strictly up to origin (capped at train_end) guarantees zero leakage
    # even if a caller mutates future targets inside the training period!
    train_end_ts = pd.Timestamp(train_end).normalize()
    train_masked_sales = sales_pivot.copy()
    train_masked_sales.loc[train_masked_sales.index > train_end_ts, :] = np.nan
    shifted_train = train_masked_sales.shift(horizon)
    item_train_mean_frame = shifted_train.expanding(min_periods=1).mean().ffill().fillna(0.0)

    # Calendar & holiday features on target date (strictly exogenous, never inspects unit_sales)
    observed_holidays = extract_observed_holiday_dates(holidays_df)
    is_hol, days_to_hol = _compute_holiday_arrays(full_dates, observed_holidays)
    date_series = pd.Series(full_dates)
    cal_df = pd.DataFrame(
        {
            "target_date": full_dates,
            "origin_date": full_dates - pd.Timedelta(days=horizon),
            "day_of_week": full_dates.day_of_week.to_numpy(dtype=np.int64),
            "day_of_month": full_dates.day.to_numpy(dtype=np.int64),
            "month": full_dates.month.to_numpy(dtype=np.int64),
            "week_of_year": full_dates.isocalendar().week.to_numpy(dtype=np.int64),
            "is_weekend": (full_dates.day_of_week >= 5).astype(np.int64),
            "is_payday": is_pay_day(date_series).to_numpy(dtype=np.int64),
            "is_holiday": is_hol,
            "days_to_next_holiday": days_to_hol,
        }
    )

    # Static item metadata (first observed metadata per item)
    item_meta = (
        work.sort_values("date", kind="mergesort")
        .drop_duplicates(subset=["item_nbr"], keep="first")
        .set_index("item_nbr")
    )
    item_family_map: dict[int, str] = {
        int(k): str(v)
        for k, v in zip(item_meta.index.tolist(), item_meta["family"].tolist(), strict=True)
    }
    item_perishable_map: dict[int, int] = {
        int(k): int(v)
        for k, v in zip(item_meta.index.tolist(), item_meta["perishable"].tolist(), strict=True)
    }
    closed_by_date = work.groupby("date")["is_closed"].max().reindex(full_dates, fill_value=False)

    per_item_frames: list[pd.DataFrame] = []
    for item_id in items:
        item_frame = cal_df.copy()
        item_frame["item_nbr"] = np.int64(item_id)
        item_frame["family"] = item_family_map[item_id]
        item_frame["perishable"] = np.int64(item_perishable_map[item_id])
        item_frame["horizon"] = np.int64(horizon)
        item_frame["onpromotion"] = promo_pivot[item_id].to_numpy(dtype=np.int64)
        item_frame["promo_days_last_14"] = promo_last_14[item_id].to_numpy(dtype=np.int64)
        item_frame["item_train_mean_sales"] = item_train_mean_frame[item_id].to_numpy(
            dtype=np.float64
        )
        for col_name, mat in lag_frames.items():
            item_frame[col_name] = mat[item_id].to_numpy(dtype=np.float64)
        for col_name, mat in roll_frames.items():
            item_frame[col_name] = mat[item_id].to_numpy(dtype=np.float64)
        if include_target:
            item_frame["y_true"] = sales_pivot[item_id].to_numpy(dtype=np.float64)
            item_frame["is_closed"] = closed_by_date.to_numpy(dtype=bool)
        per_item_frames.append(item_frame)

    result = pd.concat(per_item_frames, ignore_index=True)

    # Keep only rows that exist in original dates (or full panel dates) sorted deterministically
    key_cols = ["origin_date", "target_date"]
    output_cols = [*key_cols, *TABULAR_FEATURE_COLUMNS]
    if include_target:
        output_cols.extend(["y_true", "is_closed"])

    result = result.loc[:, output_cols].sort_values(
        ["item_nbr", "target_date", "horizon"], kind="mergesort"
    )
    result = result.reset_index(drop=True)
    return _apply_categorical_dtypes(
        result,
        item_categories=item_categories,
        family_categories=family_categories,
    )


def build_direct_horizon_features(
    df: pd.DataFrame,
    origins: Sequence[pd.Timestamp | str],
    *,
    horizon: int = DEFAULT_HORIZON,
    holidays_df: pd.DataFrame | None = None,
    train_end: pd.Timestamp | str = TRAIN_END,
    include_target: bool = True,
    allow_test_eval: bool = False,
    item_categories: Sequence[int] | None = None,
    family_categories: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Build direct multi-horizon ``h = 1..horizon`` tabular features across ``origins``.

    Implements thesis Section 3.5.4 for global direct LightGBM training and
    rolling-origin evaluation:
    - Each row corresponds to ``(item_nbr, origin_date=T, target_date=T+h, horizon=h)``.
    - Sales lags (``T-1, T-7, T-14, T-28``) and rolling stats (7, 14, 28 days)
      use strictly ``date <= T`` so mutating any ``unit_sales`` with ``date > T``
      (including ``target_date``) never alters any feature column.
    - ``item_nbr`` and ``family`` are encoded as deterministic pandas
      ``Categorical`` columns for LightGBM native categorical splits.
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}."
        raise ValueError(msg)
    if not origins:
        msg = "origins must contain at least one forecast origin timestamp."
        raise ValueError(msg)

    work = _prepare_base_panel(df)
    normalized_origins = [pd.Timestamp(o).normalize() for o in origins]
    max_target = max(o + pd.Timedelta(days=horizon) for o in normalized_origins)
    if max_target >= TEST_START and not allow_test_eval:
        get_split_bounds("test", allow_test_eval=False)

    items = sorted(int(v) for v in work["item_nbr"].unique().tolist())
    min_date = min(
        pd.Timestamp(work["date"].min()).normalize(),
        min(normalized_origins) - pd.Timedelta(days=28),
    )
    max_date = max(pd.Timestamp(work["date"].max()).normalize(), max_target)
    full_dates = pd.date_range(start=min_date, end=max_date, freq="D")

    sales_pivot = (
        work.pivot_table(index="date", columns="item_nbr", values="unit_sales", aggfunc="sum")
        .reindex(index=full_dates, columns=items, fill_value=0.0)
        .fillna(0.0)
        .astype(np.float64)
    )
    promo_pivot = (
        work.pivot_table(index="date", columns="item_nbr", values="onpromotion", aggfunc="max")
        .reindex(index=full_dates, columns=items, fill_value=0)
        .fillna(0)
        .astype(np.int64)
    )
    closed_by_date = work.groupby("date")["is_closed"].max().to_dict()

    observed_holidays = extract_observed_holiday_dates(holidays_df)
    train_end_ts = pd.Timestamp(train_end).normalize()

    item_meta = (
        work.sort_values("date", kind="mergesort")
        .drop_duplicates(subset=["item_nbr"], keep="first")
        .set_index("item_nbr")
    )

    origin_frames: list[pd.DataFrame] = []
    horizons = np.arange(1, horizon + 1, dtype=np.int64)

    for origin_ts in normalized_origins:
        # Strictly truncate sales history to date <= origin_ts
        hist_sales = sales_pivot.loc[:origin_ts]
        hist_promo = promo_pivot.loc[:origin_ts]

        lag_values: dict[str, npt.NDArray[np.float64]] = {}
        for lag in LAG_DAYS:
            lag_date = origin_ts - pd.Timedelta(days=lag)
            lag_values[f"lag_{lag}"] = np.asarray(hist_sales.loc[lag_date], dtype=np.float64)

        roll_values: dict[str, npt.NDArray[np.float64]] = {}
        for window in ROLLING_WINDOWS:
            win_start = origin_ts - pd.Timedelta(days=window - 1)
            win_slice = hist_sales.loc[win_start:origin_ts]
            roll_values[f"roll_mean_{window}"] = np.asarray(
                win_slice.mean(axis=0), dtype=np.float64
            )
            roll_values[f"roll_std_{window}"] = np.asarray(
                win_slice.std(axis=0, ddof=0), dtype=np.float64
            )

        promo_win_start = origin_ts - pd.Timedelta(days=PROMO_HISTORY_DAYS)
        promo_win_end = origin_ts - pd.Timedelta(days=1)
        promo_last_14 = np.asarray(
            hist_promo.loc[promo_win_start:promo_win_end].sum(axis=0), dtype=np.int64
        )

        train_cutoff = min(origin_ts, train_end_ts)
        train_slice = hist_sales.loc[:train_cutoff]
        item_train_mean = (
            np.asarray(train_slice.mean(axis=0), dtype=np.float64)
            if not train_slice.empty
            else np.zeros(len(items), dtype=np.float64)
        )

        perishable_map: dict[int, int] = {
            int(k): int(v)
            for k, v in zip(item_meta.index.tolist(), item_meta["perishable"].tolist(), strict=True)
        }
        family_map: dict[int, str] = {
            int(k): str(v)
            for k, v in zip(item_meta.index.tolist(), item_meta["family"].tolist(), strict=True)
        }
        item_origin_df = pd.DataFrame(
            {
                "item_nbr": np.asarray(items, dtype=np.int64),
                "origin_date": origin_ts,
                **lag_values,
                **roll_values,
                "promo_days_last_14": promo_last_14,
                "family": [family_map[i] for i in items],
                "perishable": np.asarray(
                    [perishable_map[i] for i in items], dtype=np.int64
                ),
                "item_train_mean_sales": item_train_mean,
            }
        )

        target_dates = pd.DatetimeIndex([origin_ts + pd.Timedelta(days=int(h)) for h in horizons])
        is_hol, days_to_hol = _compute_holiday_arrays(target_dates, observed_holidays)
        target_series = pd.Series(target_dates)
        horizon_df = pd.DataFrame(
            {
                "horizon": horizons,
                "target_date": target_dates,
                "day_of_week": target_dates.day_of_week.to_numpy(dtype=np.int64),
                "day_of_month": target_dates.day.to_numpy(dtype=np.int64),
                "month": target_dates.month.to_numpy(dtype=np.int64),
                "week_of_year": target_dates.isocalendar().week.to_numpy(dtype=np.int64),
                "is_weekend": (target_dates.day_of_week >= 5).astype(np.int64),
                "is_payday": is_pay_day(target_series).to_numpy(dtype=np.int64),
                "is_holiday": is_hol,
                "days_to_next_holiday": days_to_hol,
            }
        )

        merged = item_origin_df.merge(horizon_df, how="cross")

        # Exogenous promo on target day (never reads unit_sales)
        promo_by_item: dict[int, dict[pd.Timestamp, int]] = {
            i: {
                pd.Timestamp(dt): int(val)
                for dt, val in zip(promo_pivot.index.tolist(), promo_pivot[i].tolist(), strict=True)
            }
            for i in items
        }
        promo_on_target = [
            promo_by_item[int(it)][pd.Timestamp(t_dt)]
            for it, t_dt in zip(merged["item_nbr"], merged["target_date"], strict=True)
        ]
        merged["onpromotion"] = np.asarray(promo_on_target, dtype=np.int64)

        if include_target:
            sales_by_item: dict[int, dict[pd.Timestamp, float]] = {
                i: {
                    pd.Timestamp(dt): float(val)
                    for dt, val in zip(
                        sales_pivot.index.tolist(), sales_pivot[i].tolist(), strict=True
                    )
                }
                for i in items
            }
            merged["y_true"] = np.asarray(
                [
                    sales_by_item[int(it)][pd.Timestamp(t_dt)]
                    for it, t_dt in zip(merged["item_nbr"], merged["target_date"], strict=True)
                ],
                dtype=np.float64,
            )
            merged["is_closed"] = np.asarray(
                [bool(closed_by_date.get(t_dt, False)) for t_dt in merged["target_date"]],
                dtype=bool,
            )

        origin_frames.append(merged)

    combined = pd.concat(origin_frames, ignore_index=True)
    key_cols = ["origin_date", "target_date"]
    output_cols = [*key_cols, *TABULAR_FEATURE_COLUMNS]
    if include_target:
        output_cols.extend(["y_true", "is_closed"])

    combined = (
        combined.loc[:, output_cols]
        .sort_values(["item_nbr", "origin_date", "horizon"], kind="mergesort")
        .reset_index(drop=True)
    )
    return _apply_categorical_dtypes(
        combined,
        item_categories=item_categories,
        family_categories=family_categories,
    )
