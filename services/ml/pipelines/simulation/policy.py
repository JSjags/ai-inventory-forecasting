"""Python restock policy (thesis Section 3.6.3) and naive S7 baseline (Equation 3.3).

Mirrors the Go production package ``services/api/internal/restock`` so both
implementations reproduce every vector in ``contracts/restock_golden_cases.json``
(docs/RESTOCK_LOGIC.md Sections 1-5).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

CEIL_EPSILON = 1e-9

# Safety factor z lookup by service level (contracts/restock_golden_cases.json).
SERVICE_LEVEL_Z: dict[str, float] = {
    "0.900": 1.28,
    "0.950": 1.65,
    "0.975": 1.96,
    "0.990": 2.33,
}


def ceil_eps(x: float) -> float:
    """Round ``x`` up to a whole number with an epsilon guard (docs/RESTOCK_LOGIC.md §7).

    Prevents floating-point representation noise (e.g. ``12.0000000001``) from
    jumping to the next integer while preserving true ceiling behaviour.
    """
    if x <= CEIL_EPSILON:
        return 0.0
    return float(math.ceil(x - CEIL_EPSILON))


def _round4(x: float) -> float:
    """Round to 4 decimal places using half-away-from-zero to match Go's math.Round."""
    scaled = x * 10000.0
    if scaled >= 0.0:
        return math.floor(scaled + 0.5) / 10000.0
    return math.ceil(scaled - 0.5) / 10000.0


def z_for_service_level(service_level: float) -> float:
    """Return the thesis safety factor ``z`` for one of the four allowed service levels.

    Raises ``ValueError`` for service levels outside ``contracts/restock_golden_cases.json``.
    """
    key = f"{service_level:.3f}"
    if key not in SERVICE_LEVEL_Z:
        allowed = ", ".join(sorted(SERVICE_LEVEL_Z))
        msg = f"unsupported service level {key} (allowed: {allowed})"
        raise ValueError(msg)
    return SERVICE_LEVEL_Z[key]


def effective_lead_time(entered_lead_time_days: int, actual_lead_days: Sequence[int]) -> int:
    """Compute learned supplier lead time (thesis Section 3.6.3, TR8).

    After 3 or more positive actual lead times are recorded, returns
    ``ceil(max(entered_lead_time_days, mean(last 3 actuals)))``. Otherwise
    returns the trader's entered lead time unchanged (minimum 1 day).
    """
    entered = max(1, int(entered_lead_time_days))
    valid = [int(d) for d in actual_lead_days if d > 0]
    if len(valid) < 3:
        return entered
    last_three = valid[-3:]
    mean_last_three = sum(last_three) / 3.0
    return int(ceil_eps(max(float(entered), mean_last_three)))


def _sample_std(values: Sequence[float]) -> float:
    """Compute sample standard deviation (ddof=1), returning 0.0 for < 2 points."""
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    sq = sum((x - mean) ** 2 for x in values)
    return math.sqrt(sq / (n - 1))


def compute_sigma_e(
    forecast_errors: Sequence[float],
    daily_sales: Sequence[float],
) -> tuple[float, bool]:
    """Compute forecast error spread ``sigma_e`` (thesis Section 3.6.3).

    Uses the standard deviation of the latest 28 one-day-ahead forecast errors
    once at least 28 errors exist; falls back to the standard deviation of the
    latest 28 daily sales otherwise.

    Returns ``(sigma_e, from_errors)``.
    """
    if len(forecast_errors) >= 28:
        return _sample_std(forecast_errors[-28:]), True
    window = daily_sales[-28:] if len(daily_sales) > 28 else daily_sales
    return _sample_std(window), False


@dataclass(frozen=True, slots=True)
class RestockResult:
    """Intermediate and final outputs of the 6-step thesis 3.6.3 restock policy."""

    lead_time_demand: float
    safety_stock_raw: float
    safety_stock: float
    reorder_point: float
    stock_position: float
    order_needed: bool
    order_up_to_raw: float
    purchase_units: int
    order_quantity_base: float
    estimated_cost_ngn: Decimal
    limited_history: bool = False
    slow_moving: bool = False
    needs_more_sales: bool = False
    skip_reason: str = ""


def _to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def calculate_restock(
    *,
    z: float,
    sigma_e: float,
    lead_time_days: int,
    restock_interval_days: int,
    daily_forecasts: Sequence[float],
    stock_on_hand: float,
    on_order: float = 0.0,
    units_per_purchase_unit: float = 1.0,
    cost_per_purchase_unit_ngn: Decimal | int | str = Decimal("0"),
    has_history_context: bool = False,
    sales_history_days: int = 0,
    avg_daily_sales: float = 0.0,
    days_since_last_sale: int = 0,
    no_history_no_estimate: bool = False,
) -> RestockResult:
    """Execute the 6-step restock calculation (thesis Section 3.6.3, Equations 2.7-2.10).

    Rounding rules (``docs/RESTOCK_LOGIC.md`` Section 2):
    - ``SS`` used in ``ROP`` is rounded **up** to whole base units via ``ceil_eps``.
    - The buffer inside ``Q`` (``z * sigma_e * sqrt(L + R)``) is **not** rounded.
    - ``Q`` is rounded **up** to whole purchase units after dividing by
      ``units_per_purchase_unit``.
    - Monetary cost uses exact ``Decimal`` arithmetic (never binary float money).
    """
    if lead_time_days < 1:
        msg = f"lead_time_days must be >= 1, got {lead_time_days}"
        raise ValueError(msg)
    if restock_interval_days < 1:
        msg = f"restock_interval_days must be >= 1, got {restock_interval_days}"
        raise ValueError(msg)
    if units_per_purchase_unit <= 0:
        msg = f"units_per_purchase_unit must be > 0, got {units_per_purchase_unit}"
        raise ValueError(msg)
    if z < 0 or sigma_e < 0:
        msg = f"z and sigma_e must be >= 0, got z={z}, sigma_e={sigma_e}"
        raise ValueError(msg)

    cost_dec = _to_decimal(cost_per_purchase_unit_ngn)
    if cost_dec < 0:
        msg = f"cost_per_purchase_unit_ngn must be >= 0, got {cost_dec}"
        raise ValueError(msg)

    stock_pos = float(stock_on_hand) + float(on_order)

    # Edge case: no expected figure and no sales (docs/RESTOCK_LOGIC.md §4).
    if has_history_context and no_history_no_estimate:
        return RestockResult(
            lead_time_demand=0.0,
            safety_stock_raw=0.0,
            safety_stock=0.0,
            reorder_point=0.0,
            stock_position=stock_pos,
            order_needed=False,
            order_up_to_raw=0.0,
            purchase_units=0,
            order_quantity_base=0.0,
            estimated_cost_ngn=Decimal("0"),
            needs_more_sales=True,
            skip_reason="needs_more_sales",
        )

    # Edge case: no sales for 28+ days -> slow-moving, no restock (docs/RESTOCK_LOGIC.md §4).
    if has_history_context and days_since_last_sale >= 28:
        return RestockResult(
            lead_time_demand=0.0,
            safety_stock_raw=0.0,
            safety_stock=0.0,
            reorder_point=0.0,
            stock_position=stock_pos,
            order_needed=False,
            order_up_to_raw=0.0,
            purchase_units=0,
            order_quantity_base=0.0,
            estimated_cost_ngn=Decimal("0"),
            slow_moving=True,
            skip_reason="slow_moving",
        )

    horizon = lead_time_days + restock_interval_days
    if len(daily_forecasts) < horizon:
        msg = f"need at least {horizon} daily forecasts (L+R), got {len(daily_forecasts)}"
        raise ValueError(msg)

    # Step 2: DL = sum of next L daily forecasts (Equation 2.7).
    dl = 0.0
    for i in range(lead_time_days):
        val = float(daily_forecasts[i])
        if val < 0:
            msg = f"daily_forecasts[{i}] cannot be negative, got {val}"
            raise ValueError(msg)
        dl += val

    horizon_demand = dl
    for i in range(lead_time_days, horizon):
        val = float(daily_forecasts[i])
        if val < 0:
            msg = f"daily_forecasts[{i}] cannot be negative, got {val}"
            raise ValueError(msg)
        horizon_demand += val

    # Step 3: SS = z * sigma_e * sqrt(L), rounded UP to whole base units (Equation 2.8).
    ss_raw = z * sigma_e * math.sqrt(float(lead_time_days))
    limited_history = has_history_context and sales_history_days < 14
    if limited_history and avg_daily_sales > ss_raw:
        # docs/RESTOCK_LOGIC.md §4: with < 14 days of sales, SS >= 1 day's average sales.
        ss_raw = float(avg_daily_sales)
    ss = ceil_eps(ss_raw)

    # Step 4: ROP = DL + SS (Equation 2.9).
    rop = dl + ss

    # Step 6 pre-calculation: raw order-up-to quantity (Equation 2.10); buffer NOT rounded.
    buffer_lr = z * sigma_e * math.sqrt(float(horizon))
    order_up_to_raw = horizon_demand + buffer_lr - stock_pos

    ss_raw_reported = _round4(ss_raw)
    order_up_to_reported = _round4(order_up_to_raw)

    # Edge case: forecasts over L+R sum to less than one purchase unit (RESTOCK_LOGIC.md §4).
    if horizon_demand + CEIL_EPSILON < units_per_purchase_unit:
        return RestockResult(
            lead_time_demand=dl,
            safety_stock_raw=ss_raw_reported,
            safety_stock=ss,
            reorder_point=rop,
            stock_position=stock_pos,
            order_needed=False,
            order_up_to_raw=order_up_to_reported,
            purchase_units=0,
            order_quantity_base=0.0,
            estimated_cost_ngn=Decimal("0"),
            limited_history=limited_history,
            skip_reason="below_one_purchase_unit",
        )

    # Steps 5 & 6 trigger: order iff I <= ROP.
    if stock_pos > rop + CEIL_EPSILON or order_up_to_raw <= CEIL_EPSILON:
        return RestockResult(
            lead_time_demand=dl,
            safety_stock_raw=ss_raw_reported,
            safety_stock=ss,
            reorder_point=rop,
            stock_position=stock_pos,
            order_needed=False,
            order_up_to_raw=order_up_to_reported,
            purchase_units=0,
            order_quantity_base=0.0,
            estimated_cost_ngn=Decimal("0"),
            limited_history=limited_history,
            skip_reason="above_rop",
        )

    purchase_units = int(ceil_eps(order_up_to_raw / units_per_purchase_unit))
    if purchase_units <= 0:
        return RestockResult(
            lead_time_demand=dl,
            safety_stock_raw=ss_raw_reported,
            safety_stock=ss,
            reorder_point=rop,
            stock_position=stock_pos,
            order_needed=False,
            order_up_to_raw=order_up_to_reported,
            purchase_units=0,
            order_quantity_base=0.0,
            estimated_cost_ngn=Decimal("0"),
            limited_history=limited_history,
            skip_reason="above_rop",
        )

    order_quantity_base = float(purchase_units) * units_per_purchase_unit
    estimated_cost_ngn = Decimal(purchase_units) * cost_dec

    return RestockResult(
        lead_time_demand=dl,
        safety_stock_raw=ss_raw_reported,
        safety_stock=ss,
        reorder_point=rop,
        stock_position=stock_pos,
        order_needed=True,
        order_up_to_raw=order_up_to_reported,
        purchase_units=purchase_units,
        order_quantity_base=order_quantity_base,
        estimated_cost_ngn=estimated_cost_ngn,
        limited_history=limited_history,
    )


def naive_s7_order(stock_position: float, last_7_days_sales: Sequence[float]) -> int:
    """Compute the naive reorder baseline quantity (thesis Equation 3.3).

    At the end of day ``t``, ``S7(t)`` is the total units sold over days
    ``t - 6 .. t``. If ``I(t) <= S7(t)`` and ``S7(t) > 0``, order ``S7(t)``
    whole units; otherwise order ``0``. No forecast, lead time, or safety stock.
    """
    window = last_7_days_sales[-7:] if len(last_7_days_sales) > 7 else last_7_days_sales
    s7 = sum(max(0.0, float(v)) for v in window)
    if s7 <= CEIL_EPSILON:
        return 0
    if stock_position <= s7 + CEIL_EPSILON:
        return int(ceil_eps(s7))
    return 0
