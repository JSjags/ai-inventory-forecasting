"""Time-series splits, test-period guard, rolling origins, and leak-free features.

Implements thesis Table 3.9 splits, Section 3.7.1 rolling-origin evaluation,
and Section 3.5.4 leak-free LightGBM feature engineering (E04-S3,
docs/ML_PLAN.md Sections 2.2 and 3).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import numpy as np
import numpy.typing as npt
import pandas as pd

from pipelines.forecasting.make_subset import is_pay_day

SplitName = Literal["train", "val", "test"]

# Fixed split dates from thesis Table 3.9 (docs/ML_PLAN.md Section 2.2)
TRAIN_START = pd.Timestamp("2015-01-01")
TRAIN_END = pd.Timestamp("2017-04-15")
VAL_START = pd.Timestamp("2017-04-16")
VAL_END = pd.Timestamp("2017-06-15")  # 61 days
TEST_START = pd.Timestamp("2017-06-16")
TEST_END = pd.Timestamp("2017-08-15")  # 61 days

DEFAULT_HORIZON = 14
DEFAULT_STEP_DAYS = 7

LAG_DAYS: tuple[int, ...] = (1, 7, 14, 28)
ROLLING_WINDOWS: tuple[int, ...] = (7, 14, 28)
PROMO_HISTORY_DAYS = 14
MAX_DAYS_TO_HOLIDAY = 365

FEATURE_COLUMNS: tuple[str, ...] = (
    # Lags (sales at origin - 1, -7, -14, -28 days; strictly <= origin)
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    # Rolling mean and std over 7, 14, 28 days strictly up to origin
    "rolling_mean_7",
    "rolling_std_7",
    "rolling_mean_14",
    "rolling_std_14",
    "rolling_mean_28",
    "rolling_std_28",
    # Calendar features for target day
    "day_of_week",
    "day_of_month",
    "month",
    "week_of_year",
    "is_weekend",
    "is_pay_day",
    # Promotion features
    "promo_on_target_day",
    "promo_days_last_14",
    # Holiday features for target day
    "is_holiday",
    "days_to_next_holiday",
    # Item features
    "family",
    "perishable",
    "item_train_mean_sales",
    # Forecast horizon (1..14)
    "horizon",
)


class TestSplitGuardError(RuntimeError):
    """Raised when test-period data is accessed without explicit ``allow_test_eval=True``.

    Enforces thesis Table 3.9 and ML reproducibility policy: the test split
    (2017-06-16..2017-08-15) is reserved exclusively for one-shot final
    evaluation via ``pipelines.final_eval``.
    """

    __test__ = False


def _guard_test_access(
    *,
    allow_test_eval: bool,
    reason: str,
) -> None:
    if not allow_test_eval:
        msg = (
            f"Blocked access to test period ({TEST_START.date()}..{TEST_END.date()}): {reason}. "
            "Pass allow_test_eval=True only from pipelines.final_eval."
        )
        raise TestSplitGuardError(msg)


def get_split_bounds(
    split: str,
    *,
    allow_test_eval: bool = False,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return inclusive ``(start, end)`` timestamps for a thesis Table 3.9 split."""
    normalized = split.strip().lower()
    if normalized == "train":
        return TRAIN_START, TRAIN_END
    if normalized in {"val", "validation"}:
        return VAL_START, VAL_END
    if normalized == "test":
        _guard_test_access(allow_test_eval=allow_test_eval, reason="split='test' requested")
        return TEST_START, TEST_END
    msg = f"Unknown split '{split}'. Expected one of: 'train', 'val', 'test'."
    raise ValueError(msg)


def slice_split(
    df: pd.DataFrame,
    split: str,
    *,
    date_col: str = "date",
    allow_test_eval: bool = False,
) -> pd.DataFrame:
    """Slice ``df`` to a thesis Table 3.9 split, blocking ``test`` unless guarded."""
    start_ts, end_ts = get_split_bounds(split, allow_test_eval=allow_test_eval)
    dates = pd.to_datetime(df[date_col]).dt.normalize()
    return df.loc[(dates >= start_ts) & (dates <= end_ts)].copy().reset_index(drop=True)


def slice_history_up_to(
    df: pd.DataFrame,
    end_date: pd.Timestamp | str,
    *,
    date_col: str = "date",
    allow_test_eval: bool = False,
) -> pd.DataFrame:
    """Return rows with ``date <= end_date``, guarding against test-period reads."""
    end_ts = pd.Timestamp(end_date).normalize()
    if end_ts >= TEST_START:
        _guard_test_access(
            allow_test_eval=allow_test_eval,
            reason=f"history end_date={end_ts.date()} reaches test period",
        )
    dates = pd.to_datetime(df[date_col]).dt.normalize()
    return df.loc[dates <= end_ts].copy().reset_index(drop=True)


def generate_rolling_origins(
    period_start: pd.Timestamp | str,
    period_end: pd.Timestamp | str,
    *,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    allow_test_eval: bool = False,
) -> list[pd.Timestamp]:
    """Generate rolling forecast origins for ``[period_start, period_end]`` (thesis Section 3.7.1).

    For an origin ``T``, the forecast covers ``T + 1 .. T + horizon``.
    - The first origin is ``period_start - 1 day`` so ``T + 1 == period_start``.
    - Each subsequent origin advances by ``step_days`` (default 7).
    - The last origin satisfies ``T + horizon <= period_end`` so all ``horizon``
      target days fall strictly inside ``[period_start, period_end]``.
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}."
        raise ValueError(msg)
    if step_days < 1:
        msg = f"step_days must be >= 1, got {step_days}."
        raise ValueError(msg)

    start_ts = pd.Timestamp(period_start).normalize()
    end_ts = pd.Timestamp(period_end).normalize()
    if end_ts < start_ts:
        msg = f"period_end ({end_ts.date()}) must be on or after period_start ({start_ts.date()})."
        raise ValueError(msg)

    if end_ts >= TEST_START:
        _guard_test_access(
            allow_test_eval=allow_test_eval,
            reason=f"rolling period ends at {end_ts.date()}",
        )

    first_origin = start_ts - pd.Timedelta(days=1)
    last_allowed_origin = end_ts - pd.Timedelta(days=horizon)
    if first_origin > last_allowed_origin:
        return []

    origins: list[pd.Timestamp] = []
    current = first_origin
    step = pd.Timedelta(days=step_days)
    while current <= last_allowed_origin:
        origins.append(current)
        current = current + step
    return origins


def get_split_rolling_origins(
    split: str,
    *,
    horizon: int = DEFAULT_HORIZON,
    step_days: int = DEFAULT_STEP_DAYS,
    allow_test_eval: bool = False,
) -> list[pd.Timestamp]:
    """Return rolling forecast origins for a named Table 3.9 split."""
    start_ts, end_ts = get_split_bounds(split, allow_test_eval=allow_test_eval)
    return generate_rolling_origins(
        start_ts,
        end_ts,
        horizon=horizon,
        step_days=step_days,
        allow_test_eval=allow_test_eval,
    )


def extract_observed_holiday_dates(
    holidays_df: pd.DataFrame | None,
) -> npt.NDArray[np.datetime64]:
    """Extract sorted unique observed holiday/event dates (thesis Section 3.5.4).

    Follows Favorita's ``holidays_events.csv`` convention: rows with
    ``transferred == True`` represent the original un-observed date (the
    observed date appears as a separate ``Transfer`` row) and ``Work Day``
    compensatory days are excluded.
    """
    if holidays_df is None or holidays_df.empty:
        return np.array([], dtype="datetime64[D]")

    df = holidays_df.copy()
    if "transferred" in df.columns:
        transferred = df["transferred"].astype(str).str.strip().str.lower().isin({"true", "1"})
        df = df.loc[~transferred]
    if "type" in df.columns:
        df = df.loc[df["type"].astype(str).str.strip().str.lower() != "work day"]

    if df.empty:
        return np.array([], dtype="datetime64[D]")

    dates = pd.to_datetime(df["date"]).dt.normalize().dropna().unique()
    return np.sort(np.asarray(dates, dtype="datetime64[D]"))


def _holiday_features_for_dates(
    target_dates: pd.DatetimeIndex,
    observed_holidays: npt.NDArray[np.datetime64],
) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64]]:
    """Compute ``is_holiday`` and ``days_to_next_holiday`` for ``target_dates``."""
    n = len(target_dates)
    if observed_holidays.size == 0:
        return (
            np.zeros(n, dtype=np.int64),
            np.full(n, MAX_DAYS_TO_HOLIDAY, dtype=np.int64),
        )

    target_d = np.asarray(target_dates, dtype="datetime64[D]")
    idx = np.searchsorted(observed_holidays, target_d, side="left")

    is_hol = np.zeros(n, dtype=np.int64)
    days_to_next = np.full(n, MAX_DAYS_TO_HOLIDAY, dtype=np.int64)

    has_next = idx < observed_holidays.size
    if np.any(has_next):
        deltas = (observed_holidays[idx[has_next]] - target_d[has_next]).astype(np.int64)
        days_to_next[has_next] = np.minimum(deltas, MAX_DAYS_TO_HOLIDAY)
        is_hol[has_next] = (deltas == 0).astype(np.int64)

    return is_hol, days_to_next


def build_features_for_origin(
    df: pd.DataFrame,
    origin: pd.Timestamp | str,
    *,
    horizon: int = DEFAULT_HORIZON,
    holidays_df: pd.DataFrame | None = None,
    train_end: pd.Timestamp | str = TRAIN_END,
    include_target: bool = False,
    allow_test_eval: bool = False,
) -> pd.DataFrame:
    """Build leak-free direct multi-horizon features at a single origin ``T`` (thesis 3.5.4).

    Structural no-leakage guarantee:
    - All sales-derived features (lags at ``T-1, T-7, T-14, T-28``, rolling
      mean/std over ``7, 14, 28`` days, and ``item_train_mean_sales``) are
      computed strictly from rows with ``date <= T`` (and ``<= train_end`` for
      ``item_train_mean_sales``). Mutating ``unit_sales`` for any ``date > T``
      cannot affect any feature.
    - Exogenous scheduled features on target day ``T + h`` (calendar, holiday,
      and scheduled ``onpromotion``) never read ``unit_sales``.
    """
    if horizon < 1:
        msg = f"horizon must be >= 1, got {horizon}."
        raise ValueError(msg)

    origin_ts = pd.Timestamp(origin).normalize()
    last_target = origin_ts + pd.Timedelta(days=horizon)
    if last_target >= TEST_START:
        _guard_test_access(
            allow_test_eval=allow_test_eval,
            reason=f"origin={origin_ts.date()} with horizon={horizon} enters test period",
        )

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    work["item_nbr"] = work["item_nbr"].astype(np.int64)

    # Strictly truncate sales history to date <= origin so future sales cannot leak.
    history = work.loc[work["date"] <= origin_ts].copy()
    if history.empty:
        msg = f"No historical rows on or before origin {origin_ts.date()}."
        raise ValueError(msg)

    items = sorted(int(item_id) for item_id in history["item_nbr"].unique().tolist())

    # Build dense sales history matrix [dates <= origin] x [items]
    sales_pivot = history.pivot_table(
        index="date",
        columns="item_nbr",
        values="unit_sales",
        aggfunc="sum",
    )
    full_hist_dates = pd.date_range(
        start=min(sales_pivot.index.min(), origin_ts - pd.Timedelta(days=28)),
        end=origin_ts,
        freq="D",
    )
    sales_pivot = sales_pivot.reindex(index=full_hist_dates, columns=items, fill_value=0.0)
    sales_pivot = sales_pivot.fillna(0.0).astype(np.float64)

    # Lags at origin - 1, -7, -14, -28 (thesis 3.5.4)
    lag_values: dict[str, npt.NDArray[np.float64]] = {}
    for lag in LAG_DAYS:
        lag_date = origin_ts - pd.Timedelta(days=lag)
        lag_values[f"lag_{lag}"] = np.asarray(sales_pivot.loc[lag_date], dtype=np.float64)

    # Rolling mean and std over 7, 14, 28 days strictly up to origin (inclusive)
    rolling_values: dict[str, npt.NDArray[np.float64]] = {}
    for window in ROLLING_WINDOWS:
        win_start = origin_ts - pd.Timedelta(days=window - 1)
        window_slice = sales_pivot.loc[win_start:origin_ts]
        rolling_values[f"rolling_mean_{window}"] = np.asarray(
            window_slice.mean(axis=0),
            dtype=np.float64,
        )
        rolling_values[f"rolling_std_{window}"] = np.asarray(
            window_slice.std(axis=0, ddof=0),
            dtype=np.float64,
        )

    # Promo days in the 14 days before the origin: (origin - 14d) .. (origin - 1d)
    if "onpromotion" in history.columns:
        promo_hist = history.pivot_table(
            index="date",
            columns="item_nbr",
            values="onpromotion",
            aggfunc="max",
        ).reindex(index=full_hist_dates, columns=items, fill_value=0)
        promo_hist = promo_hist.fillna(0).astype(np.int64)
        promo_win_start = origin_ts - pd.Timedelta(days=PROMO_HISTORY_DAYS)
        promo_win_end = origin_ts - pd.Timedelta(days=1)
        promo_days_last_14 = promo_hist.loc[promo_win_start:promo_win_end].sum(axis=0)
    else:
        promo_days_last_14 = pd.Series(0, index=items, dtype=np.int64)

    # Item training mean daily sales: strictly <= min(origin, train_end)
    train_cutoff = min(origin_ts, pd.Timestamp(train_end).normalize())
    train_slice = history.loc[history["date"] <= train_cutoff]
    item_train_mean = (
        train_slice.groupby("item_nbr")["unit_sales"]
        .mean()
        .reindex(items)
        .fillna(0.0)
        .astype(np.float64)
    )

    # Static item metadata from history (never depends on future rows)
    item_meta_base = history.drop_duplicates(subset=["item_nbr"]).set_index("item_nbr")
    if "family" in item_meta_base.columns:
        item_family = item_meta_base["family"].reindex(items).fillna("UNKNOWN").astype(str)
    else:
        item_family = pd.Series("UNKNOWN", index=items, dtype=str)

    if "perishable" in item_meta_base.columns:
        item_perishable = (
            pd.to_numeric(item_meta_base["perishable"].reindex(items), errors="coerce")
            .fillna(0)
            .astype(np.int64)
        )
    else:
        item_perishable = pd.Series(0, index=items, dtype=np.int64)

    item_origin_df = pd.DataFrame(
        {
            "item_nbr": np.asarray(items, dtype=np.int64),
            "origin_date": origin_ts,
            **lag_values,
            **rolling_values,
            "promo_days_last_14": promo_days_last_14.reindex(items).to_numpy(dtype=np.int64),
            "family": item_family.to_numpy(dtype=str),
            "perishable": item_perishable.to_numpy(dtype=np.int64),
            "item_train_mean_sales": item_train_mean.to_numpy(dtype=np.float64),
        }
    )

    # Horizon & target-day calendar/holiday grid
    horizons = np.arange(1, horizon + 1, dtype=np.int64)
    target_dates = pd.DatetimeIndex([origin_ts + pd.Timedelta(days=int(h)) for h in horizons])
    observed_holidays = extract_observed_holiday_dates(holidays_df)
    is_hol, days_to_hol = _holiday_features_for_dates(target_dates, observed_holidays)

    target_date_series = pd.Series(target_dates)
    horizon_df = pd.DataFrame(
        {
            "horizon": horizons,
            "target_date": target_dates,
            "day_of_week": target_dates.day_of_week.to_numpy(dtype=np.int64),
            "day_of_month": target_dates.day.to_numpy(dtype=np.int64),
            "month": target_dates.month.to_numpy(dtype=np.int64),
            "week_of_year": target_dates.isocalendar().week.to_numpy(dtype=np.int64),
            "is_weekend": (target_dates.day_of_week >= 5).astype(np.int64),
            "is_pay_day": is_pay_day(target_date_series).to_numpy(dtype=np.int64),
            "is_holiday": is_hol,
            "days_to_next_holiday": days_to_hol,
        }
    )

    features = item_origin_df.merge(horizon_df, how="cross")

    # Scheduled promotion on target day (exogenous covariate; never reads unit_sales)
    if "onpromotion" in work.columns:
        promo_lookup = (
            work.loc[
                work["date"].isin(target_dates) & work["item_nbr"].isin(items),
                ["item_nbr", "date", "onpromotion"],
            ]
            .groupby(["item_nbr", "date"], as_index=False)
            .agg({"onpromotion": "max"})
            .rename(columns={"date": "target_date", "onpromotion": "promo_on_target_day"})
        )
        features = features.merge(promo_lookup, on=["item_nbr", "target_date"], how="left")
        features["promo_on_target_day"] = features["promo_on_target_day"].fillna(0).astype(np.int64)
    else:
        features["promo_on_target_day"] = np.int64(0)

    key_cols = ["item_nbr", "origin_date", "target_date"]
    output_cols = [*key_cols, *FEATURE_COLUMNS]

    if include_target:
        target_cols = ["item_nbr", "date", "unit_sales"]
        if "is_closed" in work.columns:
            target_cols.append("is_closed")
        target_lookup = (
            work.loc[
                work["date"].isin(target_dates) & work["item_nbr"].isin(items),
                target_cols,
            ]
            .drop_duplicates(subset=["item_nbr", "date"])
            .rename(columns={"date": "target_date", "unit_sales": "y_true"})
        )
        features = features.merge(target_lookup, on=["item_nbr", "target_date"], how="left")
        output_cols.append("y_true")
        if "is_closed" in features.columns:
            features["is_closed"] = features["is_closed"].fillna(False).astype(bool)
            output_cols.append("is_closed")

    features = (
        features.loc[:, output_cols]
        .sort_values(["item_nbr", "origin_date", "horizon"], kind="mergesort")
        .reset_index(drop=True)
    )
    return features


def build_features(
    df: pd.DataFrame,
    origins: Sequence[pd.Timestamp | str],
    *,
    horizon: int = DEFAULT_HORIZON,
    holidays_df: pd.DataFrame | None = None,
    train_end: pd.Timestamp | str = TRAIN_END,
    include_target: bool = False,
    allow_test_eval: bool = False,
) -> pd.DataFrame:
    """Build leak-free feature rows across multiple forecast origins (thesis Section 3.5.4)."""
    if not origins:
        msg = "origins must contain at least one forecast origin timestamp."
        raise ValueError(msg)

    frames = [
        build_features_for_origin(
            df,
            origin,
            horizon=horizon,
            holidays_df=holidays_df,
            train_end=train_end,
            include_target=include_target,
            allow_test_eval=allow_test_eval,
        )
        for origin in origins
    ]
    return pd.concat(frames, ignore_index=True)
