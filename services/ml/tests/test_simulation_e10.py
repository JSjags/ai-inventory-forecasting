"""Tests for E10-S3 & E10-S4: Python restock policy golden parity and daily simulator.

Verifies:
- FR8 / O4 golden vector parity against ``contracts/restock_golden_cases.json``
  (identical outputs to ``services/api/internal/restock``).
- O4 simulation protocol (thesis Section 3.7.3, Equations 3.3, 3.8, 3.9):
  arrivals-before-demand, lost-sales (no backlog), fill rate, stockout rate,
  naive S7 vs forecast-driven policy on identical demand and lead times,
  seeded random lead time reproducibility, and A12 censored-demand sensitivity.
"""

from __future__ import annotations

import json
import pathlib
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from pipelines.simulation.policy import (
    calculate_restock,
    compute_sigma_e,
    effective_lead_time,
    naive_s7_order,
    z_for_service_level,
)
from pipelines.simulation.simulator import (
    LOG_COLUMNS,
    ItemSimulationInput,
    SimulationConfig,
    adjust_censored_demand,
    compute_starting_stock,
    simulate_item,
    simulate_portfolio,
    write_simulation_log,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
GOLDEN_PATH = REPO_ROOT / "contracts" / "restock_golden_cases.json"


class TestFR8_O4_PythonRestockGoldenCases:  # noqa: N801
    """Parity tests against contracts/restock_golden_cases.json (FR8, O4)."""

    def test_z_by_service_level_matches_golden_table(self) -> None:
        golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        for level_str, expected_z in golden["z_by_service_level"].items():
            assert z_for_service_level(float(level_str)) == pytest.approx(expected_z, abs=1e-9)

        with pytest.raises(ValueError, match="unsupported service level"):
            z_for_service_level(0.85)

    def test_all_four_golden_cases_match_expected_exactly(self) -> None:
        golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        cases = golden["cases"]
        assert len(cases) == 4

        seen_ids: list[str] = []
        for case in cases:
            seen_ids.append(case["id"])
            inp = case["input"]
            exp = case["expected"]

            got = calculate_restock(
                z=inp["z"],
                sigma_e=inp["sigma_e"],
                lead_time_days=inp["lead_time_days"],
                restock_interval_days=inp["restock_interval_days"],
                daily_forecasts=inp["daily_forecasts"],
                stock_on_hand=inp["stock_on_hand"],
                on_order=inp["on_order"],
                units_per_purchase_unit=inp["units_per_purchase_unit"],
                cost_per_purchase_unit_ngn=Decimal(str(inp["cost_per_purchase_unit_ngn"])),
            )

            assert got.lead_time_demand == pytest.approx(exp["lead_time_demand"], abs=1e-9), case[
                "id"
            ]
            assert got.safety_stock_raw == pytest.approx(exp["safety_stock_raw"], abs=1e-4), case[
                "id"
            ]
            assert got.safety_stock == pytest.approx(exp["safety_stock"], abs=1e-9), case["id"]
            assert got.reorder_point == pytest.approx(exp["reorder_point"], abs=1e-9), case["id"]
            assert got.stock_position == pytest.approx(exp["stock_position"], abs=1e-9), case["id"]
            assert got.order_needed is exp["order_needed"], case["id"]
            assert got.order_up_to_raw == pytest.approx(exp["order_up_to_raw"], abs=1e-4), case[
                "id"
            ]
            assert got.purchase_units == exp["purchase_units"], case["id"]
            assert got.order_quantity_base == pytest.approx(exp["order_quantity_base"], abs=1e-9), (
                case["id"]
            )
            assert got.estimated_cost_ngn == Decimal(str(exp["estimated_cost_ngn"])), case["id"]

        assert seen_ids == [
            "peak-milk-thesis-3.6.3",
            "noodles-thesis-2.2.7",
            "no-order-needed",
            "stock-on-order-counts",
        ]

    def test_section_4_edge_cases_and_helpers(self) -> None:
        # Below one purchase unit over L+R -> no order.
        low = calculate_restock(
            z=1.65,
            sigma_e=0.5,
            lead_time_days=2,
            restock_interval_days=7,
            daily_forecasts=[1, 0, 0, 1, 0, 1, 0, 1, 0],
            stock_on_hand=0,
            units_per_purchase_unit=12,
            cost_per_purchase_unit_ngn=Decimal("30000"),
        )
        assert not low.order_needed
        assert low.skip_reason == "below_one_purchase_unit"
        assert low.purchase_units == 0

        # Slow-moving (28 days without sales) -> no order.
        slow = calculate_restock(
            z=1.65,
            sigma_e=1.0,
            lead_time_days=2,
            restock_interval_days=7,
            daily_forecasts=[2] * 9,
            stock_on_hand=0,
            has_history_context=True,
            sales_history_days=30,
            days_since_last_sale=28,
        )
        assert slow.slow_moving
        assert not slow.order_needed
        assert slow.skip_reason == "slow_moving"

        # Limited history (<14 days) floors SS at 1 day's average sales.
        limited = calculate_restock(
            z=1.65,
            sigma_e=0.2,
            lead_time_days=2,
            restock_interval_days=7,
            daily_forecasts=[4] * 9,
            stock_on_hand=10,
            units_per_purchase_unit=12,
            cost_per_purchase_unit_ngn=Decimal("30000"),
            has_history_context=True,
            sales_history_days=6,
            avg_daily_sales=4.0,
            days_since_last_sale=1,
        )
        assert limited.limited_history
        assert limited.safety_stock == pytest.approx(4.0)
        assert limited.reorder_point == pytest.approx(12.0)
        assert limited.order_needed

        # Learned lead time (TR8): ceil(max(entered, mean(last 3))).
        assert effective_lead_time(2, [4, 5]) == 2
        assert effective_lead_time(2, [3, 3, 4]) == 4
        assert effective_lead_time(5, [9, 8, 2, 3, 2]) == 5
        assert effective_lead_time(2, [3, 3, 3]) == 3

        # sigma_e fallback before 28 errors exist.
        sigma_sales, from_err = compute_sigma_e([1.0, -1.0], [2.0, 4.0, 6.0])
        assert not from_err
        assert sigma_sales == pytest.approx(2.0)
        sigma_err, from_err_28 = compute_sigma_e([1.0, -1.0] * 14, [0.0] * 28)
        assert from_err_28
        assert sigma_err > 1.0

    def test_eq_3_3_naive_s7_order(self) -> None:
        # S7 = 21. I = 21 <= 21 -> order 21.
        assert naive_s7_order(21.0, [3, 3, 3, 3, 3, 3, 3]) == 21
        # I = 22 > 21 -> order 0.
        assert naive_s7_order(22.0, [3, 3, 3, 3, 3, 3, 3]) == 0
        # Only last 7 days count.
        assert naive_s7_order(10.0, [100, 100, 2, 2, 2, 2, 2, 2, 2]) == 14
        # Zero sales -> no order.
        assert naive_s7_order(0.0, [0, 0, 0, 0, 0, 0, 0]) == 0


class TestO4_SimulatorProtocolAndMetrics:  # noqa: N801
    """Deterministic simulation tests for thesis Section 3.7.3 (Eq 3.3, 3.8, 3.9)."""

    def test_arrivals_before_demand_and_lost_sales_no_backlog(self) -> None:
        # Hand-verified 5-day trace:
        # Start stock = 0 (validation_sales all 0).
        # Day 0: demand=5 -> met=0, lost=5 (stockout); I=0 <= ROP so order Q arrives day 2 (L=2).
        # Day 1: demand=5 -> met=0, lost=5 (lost sales are NEVER backlogged to day 2).
        # Day 2: order arrives BEFORE demand! Demand=5 is fully met from the arrival, NOT 15!
        dates = pd.date_range("2017-06-16", periods=5, freq="D")
        forecasts = [[5.0] * 9 for _ in range(5)]
        item = ItemSimulationInput(
            item_nbr=101,
            dates=list(dates),
            demand=[5.0, 5.0, 5.0, 5.0, 5.0],
            validation_sales=[0.0] * 14,
            daily_forecasts=forecasts,
            sigma_e=1.0,
        )
        cfg = SimulationConfig(
            planned_lead_time_days=2,
            restock_interval_days=7,
            service_level=0.95,
            start_stock_days=14,
        )
        log_df, metrics = simulate_item(item, policy="restock_module", config=cfg)

        # Day 0: order placed with Q = 45 + 1.65*1*3 - 0 = 49.95 -> 50 units, arrives day 2.
        assert log_df.loc[0, "order_placed"] == 50
        assert log_df.loc[0, "met_demand"] == pytest.approx(0.0)
        assert log_df.loc[0, "lost_sales"] == pytest.approx(5.0)
        assert bool(log_df.loc[0, "stockout"]) is True

        # Day 1: still waiting; on_order = 50 > ROP (13), so no duplicate order.
        assert log_df.loc[1, "arrivals"] == pytest.approx(0.0)
        assert log_df.loc[1, "met_demand"] == pytest.approx(0.0)
        assert log_df.loc[1, "lost_sales"] == pytest.approx(5.0)
        assert log_df.loc[1, "order_placed"] == 0

        # Day 2: 50 units arrive BEFORE demand=5 -> met=5, lost=0, ending_stock=45 (no backlog!).
        assert log_df.loc[2, "arrivals"] == pytest.approx(50.0)
        assert log_df.loc[2, "met_demand"] == pytest.approx(5.0)
        assert log_df.loc[2, "lost_sales"] == pytest.approx(0.0)
        assert log_df.loc[2, "ending_stock"] == pytest.approx(45.0)
        assert bool(log_df.loc[2, "stockout"]) is False

        # Eq 3.8 fill rate: 15 / 25 = 0.60; Eq 3.9 stockout rate: 2 / 5 = 0.40.
        assert metrics.fill_rate == pytest.approx(15.0 / 25.0, abs=1e-9)
        assert metrics.stockout_rate == pytest.approx(2.0 / 5.0, abs=1e-9)
        assert metrics.orders_per_item == pytest.approx(1.0)
        assert (log_df["ending_stock"] >= 0.0).all()

    def test_61_day_portfolio_module_vs_naive_s7_and_csv_export(
        self, tmp_path: pathlib.Path
    ) -> None:
        # 61-day test window (16 Jun - 15 Aug 2017) with a demand ramp where
        # the forecast-driven restock module anticipates higher demand better than naive S7.
        dates = pd.date_range("2017-06-16", periods=61, freq="D")
        items: list[ItemSimulationInput] = []
        for idx, item_nbr in enumerate((1001, 1002, 1003)):
            base = 8.0 + 2.0 * idx
            val_sales = [base] * 61
            # Strong weekly seasonality + upward step so naive S7 lags during peaks.
            demand = [
                base + (6.0 if (d % 7) in (5, 6) else 0.0) + (4.0 if d >= 25 else 0.0)
                for d in range(61)
            ]
            # Fresh 9-day daily forecasts for each test day t.
            forecasts = [[demand[min(60, t + h)] for h in range(1, 10)] for t in range(61)]
            items.append(
                ItemSimulationInput(
                    item_nbr=item_nbr,
                    dates=list(dates),
                    demand=demand,
                    validation_sales=val_sales,
                    daily_forecasts=forecasts,
                    sigma_e=2.0,
                    prior_sales_7d=[base] * 7,
                )
            )

        assert compute_starting_stock(items[0].validation_sales) == pytest.approx(14.0 * 8.0)

        cfg = SimulationConfig(
            planned_lead_time_days=2,
            restock_interval_days=7,
            service_level=0.95,
            seed=42,
            scenario="base",
        )
        log_df, metrics_map = simulate_portfolio(items, config=cfg)

        assert set(metrics_map.keys()) == {"restock_module", "naive_s7"}
        assert list(log_df.columns) == list(LOG_COLUMNS)
        assert len(log_df) == 2 * 3 * 61

        mod_m = metrics_map["restock_module"]
        s7_m = metrics_map["naive_s7"]
        assert mod_m.total_item_days == 3 * 61
        assert s7_m.total_item_days == 3 * 61
        # Both policies face identical total demand.
        assert mod_m.total_demand == pytest.approx(s7_m.total_demand, abs=1e-9)
        assert 0.0 <= mod_m.fill_rate <= 1.0
        assert 0.0 <= s7_m.fill_rate <= 1.0
        assert 0.0 <= mod_m.stockout_rate <= 1.0
        assert 0.0 <= s7_m.stockout_rate <= 1.0
        # Forecast-driven policy with safety stock achieves high fill rate.
        assert mod_m.fill_rate >= s7_m.fill_rate
        assert mod_m.stockout_rate <= s7_m.stockout_rate
        assert mod_m.orders_per_item > 0.0
        assert s7_m.orders_per_item > 0.0

        # Verify CSV export writes cleanly to reports/simulation/log.csv shape.
        csv_path = write_simulation_log(log_df, tmp_path / "reports" / "simulation" / "log.csv")
        assert csv_path.is_file()
        reloaded = pd.read_csv(csv_path)
        assert len(reloaded) == len(log_df)
        assert list(reloaded.columns) == list(LOG_COLUMNS)

    def test_random_lead_time_reproducible_with_fixed_seed_and_shared_across_policies(self) -> None:
        dates = pd.date_range("2017-06-16", periods=61, freq="D")
        demand = [10.0 + float(d % 5) for d in range(61)]
        item = ItemSimulationInput(
            item_nbr=2001,
            dates=list(dates),
            demand=demand,
            validation_sales=[10.0] * 30,
            daily_forecasts=[[12.0] * 9 for _ in range(61)],
            sigma_e=2.5,
            prior_sales_7d=[10.0] * 7,
        )

        cfg_a = SimulationConfig(
            planned_lead_time_days=2,
            restock_interval_days=7,
            random_lead_time_choices=(1, 2, 3),
            seed=42,
            scenario="random_lead_time_1_2_3",
        )
        cfg_b = SimulationConfig(
            planned_lead_time_days=2,
            restock_interval_days=7,
            random_lead_time_choices=(1, 2, 3),
            seed=42,
            scenario="random_lead_time_1_2_3",
        )

        log_a, metrics_a = simulate_portfolio([item], config=cfg_a)
        log_b, metrics_b = simulate_portfolio([item], config=cfg_b)

        pd.testing.assert_frame_equal(log_a, log_b)
        assert metrics_a == metrics_b

        ordered_lts = set(log_a.loc[log_a["order_placed"] > 0, "actual_lead_time"].tolist())
        assert ordered_lts
        assert ordered_lts.issubset({1, 2, 3})

    def test_a12_censored_demand_sensitivity_adjustment(self) -> None:
        # 56 days of training where every open day sells 10 (Monday) .. 16 (Sunday).
        train_dates = pd.date_range("2017-04-21", periods=56, freq="D")
        train_sales = [10.0 + float(dt.day_of_week) for dt in train_dates]

        # 14 days of test with a 2-day zero run (indices 3, 4) and a single isolated zero (index 9).
        test_dates = pd.date_range("2017-06-16", periods=14, freq="D")
        test_sales = [10.0 + float(dt.day_of_week) for dt in test_dates]
        test_sales[3] = 0.0
        test_sales[4] = 0.0
        test_sales[9] = 0.0  # single-day zero must NOT be replaced

        adjusted, replaced = adjust_censored_demand(
            train_sales=train_sales,
            train_dates=list(train_dates),
            test_sales=test_sales,
            test_dates=list(test_dates),
        )

        assert bool(replaced[3]) is True
        assert bool(replaced[4]) is True
        assert bool(replaced[9]) is False
        assert adjusted[3] == pytest.approx(10.0 + float(test_dates[3].day_of_week))
        assert adjusted[4] == pytest.approx(10.0 + float(test_dates[4].day_of_week))
        assert adjusted[9] == pytest.approx(0.0)

        # Item selling on < 95% of training open days must NOT be adjusted.
        sparse_train = np.array(train_sales, dtype=np.float64)
        sparse_train[:10] = 0.0  # 46/56 = 82.1% < 95%
        unchanged, replaced_sparse = adjust_censored_demand(
            train_sales=sparse_train.tolist(),
            train_dates=list(train_dates),
            test_sales=test_sales,
            test_dates=list(test_dates),
        )
        assert not bool(replaced_sparse.any())
        assert unchanged[3] == pytest.approx(0.0)
        assert unchanged[4] == pytest.approx(0.0)
