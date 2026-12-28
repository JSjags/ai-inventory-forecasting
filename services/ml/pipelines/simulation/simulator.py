"""Deterministic daily inventory restock simulator (thesis Section 3.7.3, O4).

Implements E10-S3 and E10-S4 (docs/RESTOCK_LOGIC.md §6, Equations 3.3, 3.8, 3.9):
- Starting stock = 14 days of mean validation sales (whole units).
- Daily loop: arrivals first -> demand met from stock (unmet demand is lost,
  never backlogged) -> policy inspects stock position I = on_hand + on_order
  and places whole-unit orders arriving after L days.
- Supports fixed L (base L=2; sensitivity L=1, L=5), seeded random actual lead
  time drawn from {1, 2, 3} while planning with L=2, and censored-demand
  sensitivity adjustment (Assumption A12).
- Writes ``reports/simulation/log.csv`` when executed as a CLI module:
  ``python -m pipelines.simulation.simulator``.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt
import pandas as pd

from pipelines.forecasting.baseline import _find_repo_root, get_global_seed
from pipelines.forecasting.fetch_data import resolve_data_dir
from pipelines.forecasting.make_subset import DEFAULT_SUBSET_FILENAME, read_dataframe
from pipelines.forecasting.metrics import seasonal_naive_forecast
from pipelines.forecasting.splits import TEST_END, TEST_START, VAL_END, VAL_START, get_split_bounds
from pipelines.simulation.policy import (
    CEIL_EPSILON,
    calculate_restock,
    compute_sigma_e,
    naive_s7_order,
    z_for_service_level,
)

PolicyName = Literal["restock_module", "naive_s7"]
ALL_POLICIES: tuple[PolicyName, PolicyName] = ("restock_module", "naive_s7")

DEFAULT_START_STOCK_DAYS = 14
DEFAULT_PLANNED_LEAD_TIME = 2
DEFAULT_RESTOCK_INTERVAL = 7
DEFAULT_SERVICE_LEVEL = 0.95
DEFAULT_RANDOM_LEAD_TIMES: tuple[int, ...] = (1, 2, 3)

LOG_COLUMNS: tuple[str, ...] = (
    "scenario",
    "policy",
    "item_nbr",
    "day_index",
    "date",
    "starting_stock",
    "arrivals",
    "demand",
    "met_demand",
    "lost_sales",
    "stockout",
    "ending_stock",
    "on_order_end",
    "stock_position_end",
    "order_placed",
    "actual_lead_time",
    "reorder_point",
)


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Configuration for a deterministic restock simulation scenario (thesis 3.7.3)."""

    planned_lead_time_days: int = DEFAULT_PLANNED_LEAD_TIME
    restock_interval_days: int = DEFAULT_RESTOCK_INTERVAL
    service_level: float = DEFAULT_SERVICE_LEVEL
    start_stock_days: int = DEFAULT_START_STOCK_DAYS
    units_per_purchase_unit: float = 1.0
    random_lead_time_choices: tuple[int, ...] | None = None
    seed: int = 42
    scenario: str = "base"

    def validate(self) -> float:
        """Validate configuration parameters and return safety factor ``z``."""
        if self.planned_lead_time_days < 1:
            msg = f"planned_lead_time_days must be >= 1, got {self.planned_lead_time_days}"
            raise ValueError(msg)
        if self.restock_interval_days < 1:
            msg = f"restock_interval_days must be >= 1, got {self.restock_interval_days}"
            raise ValueError(msg)
        if self.start_stock_days < 0:
            msg = f"start_stock_days must be >= 0, got {self.start_stock_days}"
            raise ValueError(msg)
        if self.units_per_purchase_unit <= 0:
            msg = f"units_per_purchase_unit must be > 0, got {self.units_per_purchase_unit}"
            raise ValueError(msg)
        if self.random_lead_time_choices is not None:
            if len(self.random_lead_time_choices) == 0:
                msg = "random_lead_time_choices must not be empty when set"
                raise ValueError(msg)
            if any(choice < 1 for choice in self.random_lead_time_choices):
                msg = f"random_lead_time_choices must be >= 1, got {self.random_lead_time_choices}"
                raise ValueError(msg)
        return z_for_service_level(self.service_level)


@dataclass(frozen=True, slots=True)
class ItemSimulationInput:
    """All inputs needed to simulate one item across the evaluation horizon."""

    item_nbr: int
    dates: Sequence[pd.Timestamp | str]
    demand: Sequence[float]
    validation_sales: Sequence[float]
    daily_forecasts: Sequence[Sequence[float]]
    sigma_e: float | Sequence[float]
    prior_sales_7d: Sequence[float] | None = None


@dataclass(frozen=True, slots=True)
class SimulationMetrics:
    """Aggregate simulation metrics (thesis Equations 3.8 & 3.9, Section 3.7.3)."""

    policy: PolicyName
    scenario: str
    fill_rate: float
    stockout_rate: float
    avg_end_of_day_stock: float
    orders_per_item: float
    total_demand: float
    total_met_demand: float
    total_lost_sales: float
    total_stockout_days: int
    total_item_days: int
    total_orders: int
    n_items: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize metrics to a JSON-friendly dictionary."""
        return {
            "policy": self.policy,
            "scenario": self.scenario,
            "fill_rate": self.fill_rate,
            "stockout_rate": self.stockout_rate,
            "avg_end_of_day_stock": self.avg_end_of_day_stock,
            "orders_per_item": self.orders_per_item,
            "total_demand": self.total_demand,
            "total_met_demand": self.total_met_demand,
            "total_lost_sales": self.total_lost_sales,
            "total_stockout_days": self.total_stockout_days,
            "total_item_days": self.total_item_days,
            "total_orders": self.total_orders,
            "n_items": self.n_items,
        }


def compute_starting_stock(
    validation_sales: Sequence[float],
    *,
    start_stock_days: int = DEFAULT_START_STOCK_DAYS,
) -> float:
    """Compute whole-unit starting stock = ``14 * mean(validation_sales)`` (thesis 3.7.3)."""
    if start_stock_days <= 0 or len(validation_sales) == 0:
        return 0.0
    mean_val = float(np.mean(np.asarray(validation_sales, dtype=np.float64)))
    return float(max(0, round(start_stock_days * mean_val)))


def generate_actual_lead_times(
    n_days: int,
    config: SimulationConfig,
    *,
    rng: np.random.Generator | None = None,
) -> list[int]:
    """Generate the per-day actual lead time vector shared identically across policies."""
    if config.random_lead_time_choices is None:
        return [config.planned_lead_time_days] * n_days
    generator = rng if rng is not None else np.random.default_rng(config.seed)
    choices = np.asarray(config.random_lead_time_choices, dtype=np.int64)
    drawn = generator.choice(choices, size=n_days, replace=True)
    return [int(v) for v in drawn.tolist()]


def adjust_censored_demand(
    *,
    train_sales: Sequence[float],
    train_dates: Sequence[pd.Timestamp | str],
    test_sales: Sequence[float],
    test_dates: Sequence[pd.Timestamp | str],
    train_is_closed: Sequence[bool] | None = None,
    test_is_closed: Sequence[bool] | None = None,
    min_open_sale_share: float = 0.95,
    min_zero_run: int = 2,
    lookback_weeks: int = 4,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.bool_]]:
    """Apply the A12 censored-demand sensitivity adjustment (thesis Section 3.7.3).

    Assumption A12 (``docs/RESTOCK_LOGIC.md`` §6):
    If an item recorded positive sales on at least 95% of open days in training,
    any run of 2 or more consecutive zero-sales open days in the test period is
    treated as a likely stockout and its demand is replaced by the mean of the
    same weekday over the previous 4 weeks.

    Returns ``(adjusted_test_demand, replaced_mask)``.
    """
    tr_sales = np.asarray(train_sales, dtype=np.float64)
    te_sales = np.asarray(test_sales, dtype=np.float64)
    n_test = te_sales.shape[0]
    adjusted = te_sales.copy()
    replaced = np.zeros(n_test, dtype=np.bool_)

    if tr_sales.size == 0 or n_test == 0:
        return adjusted, replaced

    tr_closed = (
        np.asarray(train_is_closed, dtype=np.bool_)
        if train_is_closed is not None
        else np.zeros(tr_sales.shape[0], dtype=np.bool_)
    )
    te_closed = (
        np.asarray(test_is_closed, dtype=np.bool_)
        if test_is_closed is not None
        else np.zeros(n_test, dtype=np.bool_)
    )

    tr_open_sales = tr_sales[~tr_closed]
    if tr_open_sales.size == 0:
        return adjusted, replaced

    open_sale_share = float(np.mean(tr_open_sales > 0.0))
    if open_sale_share < min_open_sale_share:
        return adjusted, replaced

    # Build lookup of historical open-day sales by date for previous 4 same-weekdays.
    tr_ts = [pd.Timestamp(d).normalize() for d in train_dates]
    te_ts = [pd.Timestamp(d).normalize() for d in test_dates]

    sales_by_date: dict[pd.Timestamp, float] = {}
    closed_by_date: dict[pd.Timestamp, bool] = {}
    for dt, val, is_cl in zip(tr_ts, tr_sales.tolist(), tr_closed.tolist(), strict=True):
        sales_by_date[dt] = float(val)
        closed_by_date[dt] = bool(is_cl)
    for dt, val, is_cl in zip(te_ts, te_sales.tolist(), te_closed.tolist(), strict=True):
        sales_by_date[dt] = float(val)
        closed_by_date[dt] = bool(is_cl)

    # Identify runs of >= min_zero_run consecutive open days with zero sales.
    open_indices = [idx for idx in range(n_test) if not bool(te_closed[idx])]
    run: list[int] = []
    stockout_indices: list[int] = []
    for idx in open_indices:
        if te_sales[idx] <= CEIL_EPSILON:
            run.append(idx)
        else:
            if len(run) >= min_zero_run:
                stockout_indices.extend(run)
            run = []
    if len(run) >= min_zero_run:
        stockout_indices.extend(run)

    for idx in stockout_indices:
        target_date = te_ts[idx]
        weekday_vals: list[float] = []
        for week in range(1, lookback_weeks + 1):
            prev_date = target_date - pd.Timedelta(days=7 * week)
            if prev_date in sales_by_date and not closed_by_date.get(prev_date, False):
                weekday_vals.append(sales_by_date[prev_date])
        if weekday_vals:
            replacement = float(np.mean(weekday_vals))
            adjusted[idx] = replacement
            sales_by_date[target_date] = replacement
            replaced[idx] = True

    return adjusted, replaced


def compute_simulation_metrics(
    log_df: pd.DataFrame,
    *,
    policy: PolicyName,
    scenario: str = "base",
) -> SimulationMetrics:
    """Compute fill rate (Eq 3.8), stockout rate (Eq 3.9), avg stock, and orders/item."""
    if log_df.empty:
        return SimulationMetrics(
            policy=policy,
            scenario=scenario,
            fill_rate=1.0,
            stockout_rate=0.0,
            avg_end_of_day_stock=0.0,
            orders_per_item=0.0,
            total_demand=0.0,
            total_met_demand=0.0,
            total_lost_sales=0.0,
            total_stockout_days=0,
            total_item_days=0,
            total_orders=0,
            n_items=0,
        )

    total_demand = float(log_df["demand"].sum())
    total_met = float(log_df["met_demand"].sum())
    total_lost = float(log_df["lost_sales"].sum())
    total_stockout_days = int(log_df["stockout"].astype(bool).sum())
    total_item_days = int(len(log_df))
    total_orders = int((log_df["order_placed"] > 0).sum())
    n_items = int(log_df["item_nbr"].nunique())

    # Equation 3.8: fill rate = total met demand / total demand.
    fill_rate = total_met / total_demand if total_demand > CEIL_EPSILON else 1.0
    # Equation 3.9: stockout rate = item-days with unmet demand / total item-days.
    stockout_rate = total_stockout_days / total_item_days if total_item_days > 0 else 0.0
    avg_stock = float(log_df["ending_stock"].mean())
    orders_per_item = total_orders / n_items if n_items > 0 else 0.0

    return SimulationMetrics(
        policy=policy,
        scenario=scenario,
        fill_rate=fill_rate,
        stockout_rate=stockout_rate,
        avg_end_of_day_stock=avg_stock,
        orders_per_item=orders_per_item,
        total_demand=total_demand,
        total_met_demand=total_met,
        total_lost_sales=total_lost,
        total_stockout_days=total_stockout_days,
        total_item_days=total_item_days,
        total_orders=total_orders,
        n_items=n_items,
    )


def simulate_item(
    item: ItemSimulationInput,
    *,
    policy: PolicyName,
    config: SimulationConfig | None = None,
    actual_lead_times: Sequence[int] | None = None,
) -> tuple[pd.DataFrame, SimulationMetrics]:
    """Run the deterministic daily simulation for a single item (thesis Section 3.7.3).

    Daily loop order (``docs/RESTOCK_LOGIC.md`` §6):
    1. Arrivals scheduled for day ``t`` enter ``on_hand`` and leave ``on_order``.
    2. Demand ``d(t)`` is met from ``on_hand``; any unmet demand is **lost**
       (never backlogged).
    3. Policy checks stock position ``I(t) = on_hand + on_order`` and places a
       whole-unit order scheduled to arrive on day ``t + actual_lead_time[t]``.
    """
    cfg = config if config is not None else SimulationConfig()
    z = cfg.validate()

    n_days = len(item.demand)
    if len(item.dates) != n_days:
        msg = f"dates length ({len(item.dates)}) must match demand length ({n_days})"
        raise ValueError(msg)
    if policy == "restock_module" and len(item.daily_forecasts) != n_days:
        msg = (
            f"daily_forecasts length ({len(item.daily_forecasts)}) "
            f"must match demand length ({n_days})"
        )
        raise ValueError(msg)

    sigma_series: list[float]
    if isinstance(item.sigma_e, Sequence):
        if len(item.sigma_e) != n_days:
            msg = f"sigma_e length ({len(item.sigma_e)}) must match demand length ({n_days})"
            raise ValueError(msg)
        sigma_series = [float(s) for s in item.sigma_e]
    else:
        sigma_series = [float(item.sigma_e)] * n_days

    if actual_lead_times is not None:
        if len(actual_lead_times) != n_days:
            msg = (
                f"actual_lead_times length ({len(actual_lead_times)}) "
                f"must match demand length ({n_days})"
            )
            raise ValueError(msg)
        lead_times = [int(v) for v in actual_lead_times]
    else:
        lead_times = generate_actual_lead_times(n_days, cfg)

    on_hand = compute_starting_stock(
        item.validation_sales,
        start_stock_days=cfg.start_stock_days,
    )
    on_order = 0.0
    arrivals_by_day: dict[int, float] = defaultdict(float)

    # Rolling demand history for Eq 3.3 S7(t).
    if item.prior_sales_7d is not None:
        sales_history = [max(0.0, float(v)) for v in item.prior_sales_7d[-7:]]
    else:
        sales_history = [max(0.0, float(v)) for v in item.validation_sales[-7:]]

    rows: list[dict[str, Any]] = []
    for day_idx in range(n_days):
        date_str = pd.Timestamp(item.dates[day_idx]).strftime("%Y-%m-%d")

        # 1. Arrivals first.
        starting_stock = on_hand
        arrivals = arrivals_by_day.pop(day_idx, 0.0)
        if arrivals > 0.0:
            on_hand += arrivals
            on_order = max(0.0, on_order - arrivals)

        # 2. Demand met from stock; unmet demand is lost (no backlog).
        demand_today = max(0.0, float(item.demand[day_idx]))
        met_demand = min(on_hand, demand_today)
        lost_sales = max(0.0, demand_today - met_demand)
        stockout = lost_sales > CEIL_EPSILON
        on_hand = max(0.0, on_hand - met_demand)

        sales_history.append(demand_today)

        # 3. Policy checks stock position I = on_hand + on_order and places whole-unit order.
        stock_position = on_hand + on_order
        order_placed = 0
        reorder_point = 0.0
        actual_lt = 0

        if policy == "restock_module":
            res = calculate_restock(
                z=z,
                sigma_e=sigma_series[day_idx],
                lead_time_days=cfg.planned_lead_time_days,
                restock_interval_days=cfg.restock_interval_days,
                daily_forecasts=item.daily_forecasts[day_idx],
                stock_on_hand=on_hand,
                on_order=on_order,
                units_per_purchase_unit=cfg.units_per_purchase_unit,
            )
            reorder_point = res.reorder_point
            if res.order_needed:
                order_placed = round(res.order_quantity_base)
        else:
            s7_window = sales_history[-7:]
            reorder_point = float(sum(s7_window))
            order_placed = naive_s7_order(stock_position, s7_window)

        if order_placed > 0:
            actual_lt = lead_times[day_idx]
            arrivals_by_day[day_idx + actual_lt] += float(order_placed)
            on_order += float(order_placed)

        rows.append(
            {
                "scenario": cfg.scenario,
                "policy": policy,
                "item_nbr": int(item.item_nbr),
                "day_index": day_idx,
                "date": date_str,
                "starting_stock": starting_stock,
                "arrivals": arrivals,
                "demand": demand_today,
                "met_demand": met_demand,
                "lost_sales": lost_sales,
                "stockout": stockout,
                "ending_stock": on_hand,
                "on_order_end": on_order,
                "stock_position_end": on_hand + on_order,
                "order_placed": order_placed,
                "actual_lead_time": actual_lt,
                "reorder_point": reorder_point,
            }
        )

    log_df = pd.DataFrame(rows, columns=list(LOG_COLUMNS))
    metrics = compute_simulation_metrics(log_df, policy=policy, scenario=cfg.scenario)
    return log_df, metrics


def simulate_portfolio(
    items: Sequence[ItemSimulationInput],
    *,
    config: SimulationConfig | None = None,
    policies: Sequence[PolicyName] = ALL_POLICIES,
) -> tuple[pd.DataFrame, dict[PolicyName, SimulationMetrics]]:
    """Simulate one or more policies across a portfolio with identical demand and lead times.

    For random lead-time scenarios, per-item actual lead-time vectors are drawn
    once from ``np.random.default_rng(config.seed)`` in sorted ``item_nbr`` order
    and shared identically across all policies (thesis Section 3.7.3).
    """
    cfg = config if config is not None else SimulationConfig()
    cfg.validate()

    ordered_items = sorted(items, key=lambda it: int(it.item_nbr))
    rng = np.random.default_rng(cfg.seed)
    lead_times_by_item: dict[int, list[int]] = {
        int(it.item_nbr): generate_actual_lead_times(len(it.demand), cfg, rng=rng)
        for it in ordered_items
    }

    all_frames: list[pd.DataFrame] = []
    metrics_by_policy: dict[PolicyName, SimulationMetrics] = {}

    for policy in policies:
        policy_frames = [
            simulate_item(
                item,
                policy=policy,
                config=cfg,
                actual_lead_times=lead_times_by_item[int(item.item_nbr)],
            )[0]
            for item in ordered_items
        ]
        policy_df = (
            pd.concat(policy_frames, ignore_index=True)
            if policy_frames
            else pd.DataFrame(columns=list(LOG_COLUMNS))
        )
        metrics_by_policy[policy] = compute_simulation_metrics(
            policy_df,
            policy=policy,
            scenario=cfg.scenario,
        )
        all_frames.append(policy_df)

    combined_df = (
        pd.concat(all_frames, ignore_index=True)
        if all_frames
        else pd.DataFrame(columns=list(LOG_COLUMNS))
    )
    return combined_df, metrics_by_policy


def build_portfolio_inputs_from_dataframe(
    df: pd.DataFrame,
    *,
    eval_split: str = "test",
    planned_lead_time_days: int = DEFAULT_PLANNED_LEAD_TIME,
    restock_interval_days: int = DEFAULT_RESTOCK_INTERVAL,
    apply_censored_adjustment: bool = False,
    allow_test_eval: bool = False,
) -> list[ItemSimulationInput]:
    """Construct ``ItemSimulationInput`` items from a cleaned Favorita DataFrame.

    Uses fresh daily seasonal-naive forecasts (Eq 2.6, m=7) and rolling 28-day
    1-day-ahead forecast error spread ``sigma_e`` computed strictly up to each
    simulation day ``t`` (no leakage).
    """
    eval_start, eval_end = get_split_bounds(eval_split, allow_test_eval=allow_test_eval)
    work = df.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    work["item_nbr"] = work["item_nbr"].astype(np.int64)
    work["unit_sales"] = (
        pd.to_numeric(work["unit_sales"], errors="coerce").fillna(0.0).clip(lower=0.0)
    )
    if "is_closed" not in work.columns:
        work["is_closed"] = False
    else:
        work["is_closed"] = work["is_closed"].astype(bool)

    horizon = planned_lead_time_days + restock_interval_days
    items_out: list[ItemSimulationInput] = []

    for item_id in sorted(int(v) for v in work["item_nbr"].unique().tolist()):
        item_df = (
            work.loc[work["item_nbr"] == item_id, ["date", "unit_sales", "is_closed"]]
            .sort_values("date", kind="mergesort")
            .drop_duplicates(subset=["date"], keep="last")
            .set_index("date")
        )
        full_idx = pd.date_range(
            start=min(item_df.index.min(), VAL_START),
            end=max(item_df.index.max(), eval_end),
            freq="D",
        )
        sales = item_df["unit_sales"].reindex(full_idx, fill_value=0.0).astype(np.float64)
        closed = item_df["is_closed"].reindex(full_idx, fill_value=False).astype(bool)

        val_slice = sales.loc[VAL_START:VAL_END]
        eval_dates = pd.date_range(start=eval_start, end=eval_end, freq="D")
        eval_demand = sales.loc[eval_dates].to_numpy(dtype=np.float64)

        if apply_censored_adjustment:
            train_mask = full_idx < eval_start
            eval_demand, _ = adjust_censored_demand(
                train_sales=sales.loc[train_mask].to_numpy(dtype=np.float64).tolist(),
                train_dates=list(full_idx[train_mask]),
                test_sales=eval_demand.tolist(),
                test_dates=list(eval_dates),
                train_is_closed=closed.loc[train_mask].to_numpy(dtype=np.bool_).tolist(),
                test_is_closed=closed.loc[eval_dates].to_numpy(dtype=np.bool_).tolist(),
            )

        # Build fresh daily forecasts & 1-day-ahead error sigma_e strictly up to day t.
        daily_forecasts: list[list[float]] = []
        sigma_series: list[float] = []
        prior_window_start = eval_start - pd.Timedelta(days=7)
        prior_window_end = eval_start - pd.Timedelta(days=1)
        prior_sales_7d = sales.loc[prior_window_start:prior_window_end].to_numpy(dtype=np.float64)

        for day_ts in eval_dates:
            hist = sales.loc[:day_ts].to_numpy(dtype=np.float64)
            preds = seasonal_naive_forecast(hist, horizon=horizon, season_length=7)
            daily_forecasts.append([max(0.0, float(v)) for v in preds.tolist()])

            # Last 28 days of 1-day-ahead seasonal-naive errors strictly <= day_ts.
            if hist.shape[0] >= 35:
                actual_28 = hist[-28:]
                pred_28 = hist[-35:-7]
                errors_28 = (actual_28 - pred_28).tolist()
            else:
                errors_28 = []
            sigma_val, _ = compute_sigma_e(errors_28, hist[-28:].tolist())
            sigma_series.append(sigma_val)

        items_out.append(
            ItemSimulationInput(
                item_nbr=item_id,
                dates=list(eval_dates),
                demand=eval_demand.tolist(),
                validation_sales=val_slice.to_numpy(dtype=np.float64).tolist(),
                daily_forecasts=daily_forecasts,
                sigma_e=sigma_series,
                prior_sales_7d=prior_sales_7d.tolist(),
            )
        )

    return items_out


def write_simulation_log(log_df: pd.DataFrame, output_path: Path) -> Path:
    """Write the simulation log DataFrame to CSV (creating parent directories)."""
    resolved = output_path.expanduser().resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    log_df.to_csv(resolved, index=False)
    return resolved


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
            "Run the Objective 4 daily restock simulation (module vs naive S7) "
            "and write reports/simulation/log.csv."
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
        help="Processed Favorita subset (.parquet or .csv).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output CSV path (default: <repo_root>/reports/simulation/log.csv).",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=None,
        help="Optional summary JSON path (default: <output_dir>/summary.json).",
    )
    parser.add_argument(
        "--split",
        type=str,
        default="val",
        choices=("val", "test"),
        help="Evaluation split ('val' by default; 'test' requires --allow-test-eval).",
    )
    parser.add_argument(
        "--allow-test-eval",
        action="store_true",
        help="Explicitly unlock the held-out test split (2017-06-16..2017-08-15).",
    )
    parser.add_argument(
        "--lead-times",
        type=int,
        nargs="+",
        default=[DEFAULT_PLANNED_LEAD_TIME],
        help="Fixed lead times L to simulate (e.g. 2 or 1 2 5).",
    )
    parser.add_argument(
        "--restock-interval",
        type=int,
        default=DEFAULT_RESTOCK_INTERVAL,
        help=f"Planned restock interval R in days (default: {DEFAULT_RESTOCK_INTERVAL}).",
    )
    parser.add_argument(
        "--service-level",
        type=float,
        default=DEFAULT_SERVICE_LEVEL,
        help=f"Service level for safety factor z (default: {DEFAULT_SERVICE_LEVEL}).",
    )
    parser.add_argument(
        "--include-random-lead-time",
        action="store_true",
        help="Also run the random actual lead time {1, 2, 3} scenario while planning with L=2.",
    )
    parser.add_argument(
        "--include-censored-sensitivity",
        action="store_true",
        help="Also run the Assumption A12 censored-demand sensitivity scenario.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed for random lead-time draws (defaults to GLOBAL_SEED or 42).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.simulation.simulator``."""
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

    seed = get_global_seed(args.seed)
    df = read_dataframe(dataset_path)

    all_logs: list[pd.DataFrame] = []
    summaries: list[dict[str, Any]] = []

    for lead_time in args.lead_times:
        scenario_name = (
            "base" if lead_time == DEFAULT_PLANNED_LEAD_TIME else f"lead_time_{lead_time}"
        )
        items = build_portfolio_inputs_from_dataframe(
            df,
            eval_split=args.split,
            planned_lead_time_days=lead_time,
            restock_interval_days=args.restock_interval,
            allow_test_eval=args.allow_test_eval,
        )
        cfg = SimulationConfig(
            planned_lead_time_days=lead_time,
            restock_interval_days=args.restock_interval,
            service_level=args.service_level,
            seed=seed,
            scenario=scenario_name,
        )
        log_df, metrics_map = simulate_portfolio(items, config=cfg)
        all_logs.append(log_df)
        summaries.extend(m.to_dict() for m in metrics_map.values())

    if args.include_random_lead_time:
        items_rand = build_portfolio_inputs_from_dataframe(
            df,
            eval_split=args.split,
            planned_lead_time_days=DEFAULT_PLANNED_LEAD_TIME,
            restock_interval_days=args.restock_interval,
            allow_test_eval=args.allow_test_eval,
        )
        cfg_rand = SimulationConfig(
            planned_lead_time_days=DEFAULT_PLANNED_LEAD_TIME,
            restock_interval_days=args.restock_interval,
            service_level=args.service_level,
            random_lead_time_choices=DEFAULT_RANDOM_LEAD_TIMES,
            seed=seed,
            scenario="random_lead_time_1_2_3",
        )
        log_df, metrics_map = simulate_portfolio(items_rand, config=cfg_rand)
        all_logs.append(log_df)
        summaries.extend(m.to_dict() for m in metrics_map.values())

    if args.include_censored_sensitivity:
        items_cens = build_portfolio_inputs_from_dataframe(
            df,
            eval_split=args.split,
            planned_lead_time_days=DEFAULT_PLANNED_LEAD_TIME,
            restock_interval_days=args.restock_interval,
            apply_censored_adjustment=True,
            allow_test_eval=args.allow_test_eval,
        )
        cfg_cens = SimulationConfig(
            planned_lead_time_days=DEFAULT_PLANNED_LEAD_TIME,
            restock_interval_days=args.restock_interval,
            service_level=args.service_level,
            seed=seed,
            scenario="censored_demand_a12",
        )
        log_df, metrics_map = simulate_portfolio(items_cens, config=cfg_cens)
        all_logs.append(log_df)
        summaries.extend(m.to_dict() for m in metrics_map.values())

    combined = (
        pd.concat(all_logs, ignore_index=True)
        if all_logs
        else pd.DataFrame(columns=list(LOG_COLUMNS))
    )
    output_path = (
        args.output if args.output is not None else repo_root / "reports" / "simulation" / "log.csv"
    )
    saved_csv = write_simulation_log(combined, output_path)

    summary_path = (
        args.summary_output.expanduser().resolve()
        if args.summary_output is not None
        else saved_csv.parent / "summary.json"
    )
    summary_payload = {
        "split": args.split,
        "test_window": [TEST_START.strftime("%Y-%m-%d"), TEST_END.strftime("%Y-%m-%d")],
        "seed": seed,
        "log_csv": str(saved_csv),
        "scenarios": summaries,
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")
    print(f"Simulation complete ({len(combined)} rows). Log: {saved_csv}, Summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
