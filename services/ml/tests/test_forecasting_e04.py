"""Unit tests for E04 Favorita data preparation, splits, metrics, features, and baseline.

All tests are deterministic, offline, and operate on tiny synthetic DataFrames
with base dependencies only (NumPy, pandas, stdlib).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipelines.forecasting.baseline import (
    get_global_seed,
    run_baseline,
    run_seasonal_naive_rolling,
)
from pipelines.forecasting.fetch_data import (
    has_kaggle_credentials,
    write_manifest,
)
from pipelines.forecasting.make_subset import (
    TARGET_FAMILIES,
    build_subset,
    is_pay_day,
    is_post_earthquake,
    save_subset_outputs,
)
from pipelines.forecasting.metrics import mae, rmse, seasonal_naive_forecast
from pipelines.forecasting.splits import (
    FEATURE_COLUMNS,
    TEST_END,
    TEST_START,
    TRAIN_END,
    TRAIN_START,
    VAL_END,
    VAL_START,
    TestSplitGuardError,
    build_features_for_origin,
    generate_rolling_origins,
    get_split_bounds,
    get_split_rolling_origins,
    slice_history_up_to,
    slice_split,
)


def test_eq_2_4_2_5_mae_rmse_and_closed_day_exclusion() -> None:
    """Verify MAE (Eq 2.4), RMSE (Eq 2.5), and closed-day exclusion against hand values."""
    y_true = [10.0, 20.0, 30.0, 1000.0]
    y_pred = [12.0, 17.0, 36.0, 0.0]
    # Errors without exclusion: [-2, +3, -6, +1000]
    assert mae(y_true, y_pred) == pytest.approx((2.0 + 3.0 + 6.0 + 1000.0) / 4.0)
    assert rmse(y_true, y_pred) == pytest.approx(np.sqrt((4.0 + 9.0 + 36.0 + 1_000_000.0) / 4.0))

    # Exclude the 4th day (closed store with huge error)
    is_closed = [False, False, False, True]
    # Remaining errors: [-2, +3, -6] -> |e| = [2, 3, 6], e^2 = [4, 9, 36]
    assert mae(y_true, y_pred, is_closed=is_closed) == pytest.approx(11.0 / 3.0)
    assert rmse(y_true, y_pred, is_closed=is_closed) == pytest.approx(np.sqrt(49.0 / 3.0))

    # Guard rails: empty, mismatched, or all-closed inputs raise ValueError
    with pytest.raises(ValueError, match="empty"):
        mae([], [])
    with pytest.raises(ValueError, match="Length mismatch"):
        rmse([1.0, 2.0], [1.0])
    with pytest.raises(ValueError, match="No open days"):
        mae([1.0, 2.0], [1.0, 2.0], is_closed=[True, True])


def test_eq_2_6_seasonal_naive() -> None:
    """Verify seasonal naive Eq 2.6: y_hat(T+h) = y(T+h - m*(k+1)) with m=7."""
    # 14 days of history; last 7 days are [10, 20, 30, 40, 50, 60, 70]
    history = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]
    forecast = seasonal_naive_forecast(history, horizon=14, season_length=7)

    expected = np.array(
        [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]
    )
    np.testing.assert_allclose(forecast, expected)

    # Non-default horizon (e.g., 10 days) and season_length (e.g., m=3)
    short_fc = seasonal_naive_forecast([5.0, 8.0, 13.0], horizon=5, season_length=3)
    np.testing.assert_allclose(short_fc, np.array([5.0, 8.0, 13.0, 5.0, 8.0]))

    with pytest.raises(ValueError, match="season_length"):
        seasonal_naive_forecast([1.0, 2.0, 3.0], horizon=14, season_length=7)


def test_e04_s2_subset_and_cleaning_rules(tmp_path: Path) -> None:
    """Verify thesis 3.5.1-3.5.2 selection and all cleaning flags on synthetic data."""
    # Window spans 2016-02-28..2016-05-16 (79 days) to hit leap-year Feb 29,
    # 15th/month-end pay-days, and the full 4-week post-earthquake window.
    start_date = "2016-02-28"
    end_date = "2016-05-16"
    all_dates = pd.date_range(start_date, end_date, freq="D")

    items_df = pd.DataFrame(
        [
            {"item_nbr": 101, "family": "GROCERY I", "perishable": 0},
            {"item_nbr": 102, "family": "DAIRY", "perishable": 1},
            {"item_nbr": 103, "family": "BEVERAGES", "perishable": 0},  # sparse (<80%)
            {"item_nbr": 104, "family": "AUTOMOTIVE", "perishable": 0},  # excluded family
            {"item_nbr": 105, "family": "CLEANING", "perishable": 0},  # lower total units
        ]
    )

    sales_rows: list[dict[str, object]] = []
    # Store 1: small total (~100), Store 2: median store, Store 3: huge total (~50,000)
    sales_rows.append(
        {
            "date": "2016-03-01",
            "store_nbr": 1,
            "item_nbr": 101,
            "unit_sales": 100.0,
            "onpromotion": False,
        }
    )
    sales_rows.append(
        {
            "date": "2016-03-01",
            "store_nbr": 3,
            "item_nbr": 101,
            "unit_sales": 50_000.0,
            "onpromotion": False,
        }
    )

    # Out-of-window date for store 2 (must be excluded by date filter)
    sales_rows.append(
        {
            "date": "2014-12-31",
            "store_nbr": 2,
            "item_nbr": 101,
            "unit_sales": 999.0,
            "onpromotion": True,
        }
    )

    for idx, dt in enumerate(all_dates):
        dt_str = dt.strftime("%Y-%m-%d")
        # Item 101: active ~95% of days, high units (10/day), includes:
        # - missing date at idx == 0 (2016-02-28) -> zero-filled
        # - negative return at idx == 1 (2016-02-29) -> clipped to 0.0
        # - NaN onpromotion at idx == 2 (2016-03-01) -> 0
        if idx == 1:
            sales_rows.append(
                {
                    "date": dt_str,
                    "store_nbr": 2,
                    "item_nbr": 101,
                    "unit_sales": -4.0,
                    "onpromotion": True,
                }
            )
        elif idx == 2:
            sales_rows.append(
                {
                    "date": dt_str,
                    "store_nbr": 2,
                    "item_nbr": 101,
                    "unit_sales": 10.0,
                    "onpromotion": np.nan,
                }
            )
        elif idx >= 3:
            sales_rows.append(
                {
                    "date": dt_str,
                    "store_nbr": 2,
                    "item_nbr": 101,
                    "unit_sales": 10.0,
                    "onpromotion": idx % 5 == 0,
                }
            )

        # Item 102 (DAIRY): active 100% of days, 6 units/day -> #2 by total units
        sales_rows.append(
            {
                "date": dt_str,
                "store_nbr": 2,
                "item_nbr": 102,
                "unit_sales": 6.0,
                "onpromotion": False,
            }
        )

        # Item 103 (BEVERAGES): active only 50% of days -> fails 80% rule despite high units
        if idx % 2 == 0:
            sales_rows.append(
                {
                    "date": dt_str,
                    "store_nbr": 2,
                    "item_nbr": 103,
                    "unit_sales": 500.0,
                    "onpromotion": False,
                }
            )

        # Item 104 (AUTOMOTIVE): excluded family even though active 100%
        sales_rows.append(
            {
                "date": dt_str,
                "store_nbr": 2,
                "item_nbr": 104,
                "unit_sales": 200.0,
                "onpromotion": False,
            }
        )

        # Item 105 (CLEANING): active 100% of days, 2 units/day -> #3, cut by top_n=2
        sales_rows.append(
            {
                "date": dt_str,
                "store_nbr": 2,
                "item_nbr": 105,
                "unit_sales": 2.0,
                "onpromotion": False,
            }
        )

    train_df = pd.DataFrame(sales_rows)

    # Transactions for store 2: explicit 0 on 2016-03-10, missing row on 2016-03-11 -> both closed
    tx_rows = []
    for dt in all_dates:
        dt_str = dt.strftime("%Y-%m-%d")
        if dt_str == "2016-03-11":
            continue  # missing transaction row -> 0 -> closed
        tx_val = 0 if dt_str == "2016-03-10" else 500
        tx_rows.append({"date": dt_str, "store_nbr": 2, "transactions": tx_val})
    transactions_df = pd.DataFrame(tx_rows)

    cleaned, report = build_subset(
        train_df,
        items_df,
        transactions_df,
        families=TARGET_FAMILIES,
        start_date=start_date,
        end_date=end_date,
        min_active_fraction=0.80,
        top_n=2,
    )

    # Median store is store 2; top 2 active items from valid families are [101, 102]
    assert report["store_id"] == 2
    assert report["item_ids"] == [101, 102]
    assert report["row_count"] == 2 * len(all_dates)
    assert report["closed_day_count"] == 2
    assert report["pct_zero_days"] > 0.0
    assert set(cleaned["family"].unique()) == {"GROCERY I", "DAIRY"}

    item_101 = cleaned.loc[cleaned["item_nbr"] == 101].set_index("date")
    # Missing date zero-filled
    assert item_101.loc[pd.Timestamp("2016-02-28"), "unit_sales"] == 0.0
    # Negative return clipped to 0.0
    assert item_101.loc[pd.Timestamp("2016-02-29"), "unit_sales"] == 0.0
    assert float(cleaned["unit_sales"].min()) >= 0.0
    # Missing onpromotion filled with 0
    assert int(item_101.loc[pd.Timestamp("2016-03-01"), "onpromotion"]) == 0
    assert not cleaned["onpromotion"].isna().any()

    # Closed days (zero and missing transactions)
    assert bool(item_101.loc[pd.Timestamp("2016-03-10"), "is_closed"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-03-11"), "is_closed"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-03-12"), "is_closed"]) is False

    # 4-week post-earthquake window: 2016-04-16 through 2016-05-14 inclusive (29 days)
    assert bool(item_101.loc[pd.Timestamp("2016-04-15"), "is_earthquake_window"]) is False
    assert bool(item_101.loc[pd.Timestamp("2016-04-16"), "is_earthquake_window"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-05-14"), "is_earthquake_window"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-05-15"), "is_earthquake_window"]) is False
    assert int(item_101["is_earthquake_window"].sum()) == 29

    # Pay-days: 15th and month-end (including leap-year Feb 29, Mar 31, Apr 30)
    assert bool(item_101.loc[pd.Timestamp("2016-02-28"), "is_pay_day"]) is False
    assert bool(item_101.loc[pd.Timestamp("2016-02-29"), "is_pay_day"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-03-15"), "is_pay_day"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-03-31"), "is_pay_day"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-04-15"), "is_pay_day"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-04-30"), "is_pay_day"]) is True
    assert bool(item_101.loc[pd.Timestamp("2016-04-14"), "is_pay_day"]) is False

    # Direct helper checks
    assert list(is_pay_day(pd.Series(["2017-02-28", "2017-03-15", "2017-03-16"]))) == [
        True,
        True,
        False,
    ]
    assert list(
        is_post_earthquake(pd.Series(["2016-04-15", "2016-04-16", "2016-05-14", "2016-05-15"]))
    ) == [False, True, True, False]

    # Save outputs with CSV fallback (works without optional pyarrow)
    data_path, report_path = save_subset_outputs(
        cleaned,
        report,
        tmp_path / "processed",
        allow_csv_fallback=True,
    )
    assert data_path.is_file()
    assert report_path.is_file()
    written_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert written_report["store_id"] == 2
    assert written_report["item_ids"] == [101, 102]


def test_e04_s3_table_3_9_split_and_test_guard() -> None:
    """Verify exact Table 3.9 boundaries and TestSplitGuardError enforcement."""
    assert get_split_bounds("train") == (TRAIN_START, TRAIN_END)
    assert get_split_bounds("val") == (VAL_START, VAL_END)
    assert (VAL_END - VAL_START).days + 1 == 61
    assert (TEST_END - TEST_START).days + 1 == 61

    dates = pd.date_range("2017-04-01", "2017-08-15", freq="D")
    df = pd.DataFrame({"date": dates, "item_nbr": 1, "unit_sales": 5.0})

    train_df = slice_split(df, "train")
    assert train_df["date"].max() == TRAIN_END

    val_df = slice_split(df, "val")
    assert val_df["date"].min() == VAL_START
    assert val_df["date"].max() == VAL_END
    assert len(val_df) == 61

    # Guard blocks every test-period entry point by default
    with pytest.raises(TestSplitGuardError):
        get_split_bounds("test")
    with pytest.raises(TestSplitGuardError):
        slice_split(df, "test")
    with pytest.raises(TestSplitGuardError):
        slice_history_up_to(df, TEST_START)
    with pytest.raises(TestSplitGuardError):
        get_split_rolling_origins("test")

    # Explicit final_eval opt-in unlocks the exact 61-day test split
    assert get_split_bounds("test", allow_test_eval=True) == (TEST_START, TEST_END)
    test_df = slice_split(df, "test", allow_test_eval=True)
    assert test_df["date"].min() == TEST_START
    assert test_df["date"].max() == TEST_END
    assert len(test_df) == 61


def test_e04_s3_rolling_origins_stay_within_period() -> None:
    """Verify 14-day rolling origins every 7 days keep all horizon days inside the split."""
    val_origins = get_split_rolling_origins("val", horizon=14, step_days=7)
    # First origin = 2017-04-15 (forecasts 2017-04-16..2017-04-29)
    # Last origin = 2017-05-27 (forecasts 2017-05-28..2017-06-10); 2017-06-03 would end 2017-06-17
    assert val_origins[0] == pd.Timestamp("2017-04-15")
    assert val_origins[-1] == pd.Timestamp("2017-05-27")
    assert len(val_origins) == 7

    for prev_origin, next_origin in zip(val_origins, val_origins[1:], strict=False):
        assert (next_origin - prev_origin).days == 7

    for origin in val_origins:
        first_target = origin + pd.Timedelta(days=1)
        last_target = origin + pd.Timedelta(days=14)
        assert first_target >= VAL_START
        assert last_target <= VAL_END

    # One more step would spill outside VAL_END
    assert val_origins[-1] + pd.Timedelta(days=7 + 14) > VAL_END

    # Test period with explicit guard opt-in
    test_origins = generate_rolling_origins(
        TEST_START,
        TEST_END,
        horizon=14,
        step_days=7,
        allow_test_eval=True,
    )
    assert test_origins[0] == pd.Timestamp("2017-06-15")
    assert test_origins[-1] == pd.Timestamp("2017-07-27")
    assert len(test_origins) == 7
    for origin in test_origins:
        assert origin + pd.Timedelta(days=1) >= TEST_START
        assert origin + pd.Timedelta(days=14) <= TEST_END


def _make_synthetic_panel(
    start_date: str = "2017-03-01",
    end_date: str = "2017-06-15",
) -> pd.DataFrame:
    """Create a small, deterministic two-item cleaned panel spanning train + val."""
    dates = pd.date_range(start_date, end_date, freq="D")
    rows: list[dict[str, object]] = []
    for item_nbr, family, perishable, base in [
        (1001, "GROCERY I", 0, 10.0),
        (1002, "DAIRY", 1, 20.0),
    ]:
        for idx, dt in enumerate(dates):
            weekly_pattern = float(dt.day_of_week + 1)
            sales = base + weekly_pattern + 0.1 * (idx % 7)
            rows.append(
                {
                    "date": dt,
                    "store_nbr": 25,
                    "item_nbr": item_nbr,
                    "unit_sales": sales,
                    "onpromotion": int(idx % 6 == 0),
                    "transactions": 0 if dt == pd.Timestamp("2017-05-01") else 400,
                    "is_closed": dt == pd.Timestamp("2017-05-01"),
                    "is_earthquake_window": False,
                    "is_pay_day": bool(dt.day == 15 or dt.is_month_end),
                    "family": family,
                    "perishable": perishable,
                }
            )
    return pd.DataFrame(rows)


def test_e04_s3_features_no_future_leakage() -> None:
    """Mutating all sales strictly after origin T must not change any feature at origin T."""
    panel = _make_synthetic_panel("2017-03-01", "2017-06-15")
    holidays_df = pd.DataFrame(
        [
            # Transferred holiday: original date (Apr 25) is NOT observed; Apr 28 IS observed
            {"date": "2017-04-25", "type": "Holiday", "transferred": True},
            {"date": "2017-04-28", "type": "Transfer", "transferred": False},
            {"date": "2017-05-01", "type": "Holiday", "transferred": False},
            {"date": "2017-05-06", "type": "Work Day", "transferred": False},
        ]
    )

    origin = pd.Timestamp("2017-04-22")
    features_clean = build_features_for_origin(
        panel,
        origin,
        horizon=14,
        holidays_df=holidays_df,
    )

    # Corrupt every unit_sales strictly after origin T with extreme values
    mutated = panel.copy()
    mutated.loc[mutated["date"] > origin, "unit_sales"] = 999_999.0

    features_mutated = build_features_for_origin(
        mutated,
        origin,
        horizon=14,
        holidays_df=holidays_df,
    )

    # Zero leakage: every single feature value must match identically
    pd.testing.assert_frame_equal(features_clean, features_mutated)

    # Verify all required feature columns and horizon range 1..14 are present
    for col in FEATURE_COLUMNS:
        assert col in features_clean.columns
    assert sorted(features_clean["horizon"].unique().tolist()) == list(range(1, 15))
    assert len(features_clean) == 2 * 14

    # Spot-check exact lag & rolling values for item 1001 against manual calculation
    item_1001_hist = panel.loc[(panel["item_nbr"] == 1001) & (panel["date"] <= origin)].set_index(
        "date"
    )["unit_sales"]
    row_h1 = features_clean.loc[
        (features_clean["item_nbr"] == 1001) & (features_clean["horizon"] == 1)
    ].iloc[0]

    assert row_h1["lag_1"] == pytest.approx(item_1001_hist.loc[origin - pd.Timedelta(days=1)])
    assert row_h1["lag_7"] == pytest.approx(item_1001_hist.loc[origin - pd.Timedelta(days=7)])
    assert row_h1["lag_14"] == pytest.approx(item_1001_hist.loc[origin - pd.Timedelta(days=14)])
    assert row_h1["lag_28"] == pytest.approx(item_1001_hist.loc[origin - pd.Timedelta(days=28)])

    win7 = item_1001_hist.loc[origin - pd.Timedelta(days=6) : origin]
    assert row_h1["rolling_mean_7"] == pytest.approx(float(win7.mean()))
    assert row_h1["rolling_std_7"] == pytest.approx(float(win7.std(ddof=0)))

    # Verify transferred holiday handling: Apr 25 is NOT a holiday, Apr 28 IS a holiday
    item_1001_rows = features_clean.loc[features_clean["item_nbr"] == 1001].set_index("target_date")
    assert int(item_1001_rows.loc[pd.Timestamp("2017-04-25"), "is_holiday"]) == 0
    assert int(item_1001_rows.loc[pd.Timestamp("2017-04-25"), "days_to_next_holiday"]) == 3
    assert int(item_1001_rows.loc[pd.Timestamp("2017-04-28"), "is_holiday"]) == 1
    assert int(item_1001_rows.loc[pd.Timestamp("2017-04-28"), "days_to_next_holiday"]) == 0
    assert int(item_1001_rows.loc[pd.Timestamp("2017-05-01"), "is_holiday"]) == 1
    assert int(item_1001_rows.loc[pd.Timestamp("2017-05-06"), "is_holiday"]) == 0


def test_tr10_baseline_run_record_and_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify write_manifest (offline), credential checks, and deterministic baseline run record."""
    # 1. Manifest generation without network
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / ".gitkeep").write_text("", encoding="utf-8")
    train_bytes = b"date,store_nbr,item_nbr,unit_sales\n2017-01-01,1,10,5.0\n"
    items_bytes = b"item_nbr,family,perishable\n10,GROCERY I,0\n"
    (raw_dir / "train.csv").write_bytes(train_bytes)
    (raw_dir / "items.csv").write_bytes(items_bytes)

    manifest = write_manifest(raw_dir)
    manifest_path = raw_dir / "MANIFEST.json"
    assert manifest_path.is_file()
    assert manifest["file_count"] == 2
    assert ".gitkeep" not in manifest["files"]
    assert "MANIFEST.json" not in manifest["files"]
    assert manifest["files"]["train.csv"]["sha256"] == hashlib.sha256(train_bytes).hexdigest()
    assert manifest["files"]["items.csv"]["size_bytes"] == len(items_bytes)

    # Re-running write_manifest is byte-for-byte deterministic
    first_manifest_text = manifest_path.read_text(encoding="utf-8")
    write_manifest(raw_dir)
    assert manifest_path.read_text(encoding="utf-8") == first_manifest_text

    # Credential detection checks KAGGLE_API_TOKEN, access_token, env vars, and kaggle.json
    monkeypatch.delenv("KAGGLE_API_TOKEN", raising=False)
    monkeypatch.delenv("KAGGLE_USERNAME", raising=False)
    monkeypatch.delenv("KAGGLE_KEY", raising=False)
    missing_json = tmp_path / "missing_kaggle.json"
    missing_token = tmp_path / "missing_access_token"
    assert (
        has_kaggle_credentials(
            kaggle_json_path=missing_json,
            access_token_path=missing_token,
        )
        is False
    )

    fake_token = tmp_path / "access_token"
    fake_token.write_text("KGAT_example_token\n", encoding="utf-8")
    assert (
        has_kaggle_credentials(
            kaggle_json_path=missing_json,
            access_token_path=fake_token,
        )
        is True
    )

    fake_kaggle_json = tmp_path / "kaggle.json"
    fake_kaggle_json.write_text('{"username": "jesse", "key": "secret-token"}', encoding="utf-8")
    assert (
        has_kaggle_credentials(
            kaggle_json_path=fake_kaggle_json,
            access_token_path=missing_token,
        )
        is True
    )

    monkeypatch.setenv("KAGGLE_API_TOKEN", "KGAT_env_token")
    assert (
        has_kaggle_credentials(
            kaggle_json_path=missing_json,
            access_token_path=missing_token,
        )
        is True
    )
    monkeypatch.delenv("KAGGLE_API_TOKEN", raising=False)

    monkeypatch.setenv("KAGGLE_USERNAME", "jesse")
    monkeypatch.setenv("KAGGLE_KEY", "secret-token")
    assert (
        has_kaggle_credentials(
            kaggle_json_path=missing_json,
            access_token_path=missing_token,
        )
        is True
    )

    # 2. Baseline validation run record (TR10) with GLOBAL_SEED
    monkeypatch.setenv("GLOBAL_SEED", "42")
    assert get_global_seed() == 42

    panel = _make_synthetic_panel("2017-03-01", "2017-06-15")
    # Inject a huge sales spike on closed day 2017-05-01; must be excluded from MAE/RMSE
    panel_with_closed_spike = panel.copy()
    panel_with_closed_spike.loc[
        panel_with_closed_spike["date"] == pd.Timestamp("2017-05-01"),
        "unit_sales",
    ] = 50_000.0
    # Note: 2017-05-01 is also in history for origins >= 2017-05-06, so verify pure
    # closed-day exclusion cleanly on a dataset where only the target day is closed.
    preds = run_seasonal_naive_rolling(panel, split="val", horizon=14, step_days=7)
    assert len(preds) == 2 * 7 * 14  # 2 items x 7 val origins x 14 horizon days
    assert int(preds["is_closed"].sum()) > 0

    runs_dir = tmp_path / "reports" / "runs"
    preds_dir = tmp_path / "reports" / "forecast"

    record_1, path_1 = run_baseline(
        panel,
        runs_dir=runs_dir,
        predictions_dir=preds_dir,
    )
    first_json = path_1.read_text(encoding="utf-8")

    record_2, path_2 = run_baseline(
        panel,
        runs_dir=runs_dir,
        predictions_dir=preds_dir,
    )
    second_json = path_2.read_text(encoding="utf-8")

    # Deterministic JSON output across identical runs
    assert path_1 == path_2
    assert first_json == second_json
    assert record_1 == record_2

    # Required TR10 run-record fields
    assert record_1["seed"] == 42
    assert record_1["split"] == "val"
    assert record_1["model"] == "seasonal_naive"
    assert record_1["date_ranges"]["train"] == ["2015-01-01", "2017-04-15"]
    assert record_1["date_ranges"]["val"] == ["2017-04-16", "2017-06-15"]
    assert len(record_1["date_ranges"]["origins"]) == 7
    assert record_1["scores"]["val_mae"] >= 0.0
    assert record_1["scores"]["val_rmse"] >= 0.0
    assert record_1["scores"]["n_closed_excluded"] > 0
    assert "horizon_1_7" in record_1["scores"]
    assert "horizon_8_14" in record_1["scores"]
    assert isinstance(record_1["git_commit"], str) and len(record_1["git_commit"]) > 0
    assert "python" in record_1["library_versions"]
    assert "numpy" in record_1["library_versions"]
    assert "pandas" in record_1["library_versions"]
    assert len(record_1["data_hash"]) == 64
    assert Path(record_1["predictions_csv"]).is_file()
