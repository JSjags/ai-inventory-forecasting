"""Unit tests for E05 forecasting features, tuning, comparison, Wilcoxon test, and final_eval.

All tests are deterministic, offline, and run with base dependencies only
(NumPy, pandas, stdlib) without requiring optional LightGBM, Prophet, or SciPy.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipelines.forecasting.compare import compare_models, wilcoxon_signed_rank_test
from pipelines.forecasting.features import (
    CATEGORICAL_FEATURE_COLUMNS,
    TABULAR_FEATURE_COLUMNS,
    build_direct_horizon_features,
    build_tabular_features,
)
from pipelines.forecasting.final_eval import (
    FINAL_RESULTS_FILENAME,
    FinalEvalGuardError,
    run_final_eval,
)
from pipelines.forecasting.final_eval import main as final_eval_main
from pipelines.forecasting.train_lgbm import (
    build_forecast_manifest,
    build_lgbm_param_grid,
)
from pipelines.forecasting.train_prophet import (
    build_prophet_holidays,
    build_prophet_param_grid,
)


def _make_synthetic_panel(
    start: str = "2017-01-01",
    end: str = "2017-06-15",
    items: tuple[int, ...] = (101, 102, 103),
) -> pd.DataFrame:
    dates = pd.date_range(start, end, freq="D")
    rng = np.random.default_rng(42)
    rows: list[dict[str, object]] = []
    families = {101: "GROCERY I", 102: "BEVERAGES", 103: "DAIRY"}
    for item_nbr in items:
        base = 20.0 + (item_nbr % 10) * 5.0
        for idx, dt in enumerate(dates):
            weekly = 6.0 if dt.day_of_week >= 5 else 0.0
            sales = max(0.0, round(base + weekly + float(rng.normal(0.0, 2.0)), 2))
            rows.append(
                {
                    "date": dt,
                    "item_nbr": item_nbr,
                    "unit_sales": sales,
                    "onpromotion": int(idx % 10 == 0),
                    "family": families.get(item_nbr, "GROCERY I"),
                    "perishable": int(item_nbr == 103),
                    "is_closed": False,
                }
            )
    return pd.DataFrame(rows)


class TestO2_FeatureBuilderNoLeakage:  # noqa: N801 - requirement-ID test class name
    """Prove features at target date t NEVER inspect unit_sales at t or t+k (thesis 3.5.4)."""

    def test_tabular_features_h1_and_h7_unaffected_by_target_or_future_mutation(self) -> None:
        df = _make_synthetic_panel(start="2017-02-01", end="2017-05-31")
        holidays_df = pd.DataFrame(
            [
                {
                    "date": "2017-05-01",
                    "type": "Holiday",
                    "description": "Labor Day",
                    "transferred": False,
                },
                {
                    "date": "2017-05-10",
                    "type": "Holiday",
                    "description": "Moved",
                    "transferred": True,
                },
                {
                    "date": "2017-05-12",
                    "type": "Work Day",
                    "description": "Compensatory",
                    "transferred": False,
                },
            ]
        )

        target_t = pd.Timestamp("2017-05-15")
        mutated = df.copy()
        # Aggressively poison unit_sales at t and all future dates >= t
        mutated.loc[mutated["date"] >= target_t, "unit_sales"] = 999_999.0

        for horizon in (1, 7):
            feat_clean = build_tabular_features(
                df,
                horizon=horizon,
                holidays_df=holidays_df,
                include_target=False,
            )
            feat_mutated = build_tabular_features(
                mutated,
                horizon=horizon,
                holidays_df=holidays_df,
                include_target=False,
            )

            # Verify required columns and categorical dtype for item_nbr
            for col in (
                "lag_1",
                "lag_7",
                "lag_14",
                "lag_28",
                "roll_mean_7",
                "roll_std_7",
                "roll_mean_28",
                "day_of_week",
                "day_of_month",
                "is_weekend",
                "is_payday",
                "onpromotion",
                "is_holiday",
                "item_nbr",
            ):
                assert col in feat_clean.columns
            for cat_col in CATEGORICAL_FEATURE_COLUMNS:
                assert isinstance(feat_clean[cat_col].dtype, pd.CategoricalDtype)

            # Every row up to and including target_t must be bit-for-bit identical!
            clean_at_t = feat_clean.loc[feat_clean["target_date"] <= target_t].reset_index(
                drop=True
            )
            mut_at_t = feat_mutated.loc[feat_mutated["target_date"] <= target_t].reset_index(
                drop=True
            )
            pd.testing.assert_frame_equal(
                clean_at_t.loc[:, list(TABULAR_FEATURE_COLUMNS)],
                mut_at_t.loc[:, list(TABULAR_FEATURE_COLUMNS)],
            )

            # Verify payday on 15th and month-end (May 31), and Labor Day holiday (May 1)
            may15 = feat_clean.loc[feat_clean["target_date"] == pd.Timestamp("2017-05-15")]
            may31 = feat_clean.loc[feat_clean["target_date"] == pd.Timestamp("2017-05-31")]
            may14 = feat_clean.loc[feat_clean["target_date"] == pd.Timestamp("2017-05-14")]
            may01 = feat_clean.loc[feat_clean["target_date"] == pd.Timestamp("2017-05-01")]
            may10 = feat_clean.loc[feat_clean["target_date"] == pd.Timestamp("2017-05-10")]

            assert (may15["is_payday"] == 1).all()
            assert (may31["is_payday"] == 1).all()
            assert (may14["is_payday"] == 0).all()
            assert (may01["is_holiday"] == 1).all()
            assert (may10["is_holiday"] == 0).all()  # transferred holiday excluded

    def test_direct_horizon_features_unaffected_by_future_mutation(self) -> None:
        df = _make_synthetic_panel(start="2017-02-01", end="2017-06-15")
        origin = pd.Timestamp("2017-05-01")
        mutated = df.copy()
        mutated.loc[mutated["date"] > origin, "unit_sales"] = 777_777.0

        clean_f = build_direct_horizon_features(df, [origin], horizon=14, include_target=False)
        mut_f = build_direct_horizon_features(mutated, [origin], horizon=14, include_target=False)

        assert len(clean_f) == 3 * 14
        pd.testing.assert_frame_equal(
            clean_f.loc[:, list(TABULAR_FEATURE_COLUMNS)],
            mut_f.loc[:, list(TABULAR_FEATURE_COLUMNS)],
        )


class TestO2_WilcoxonAndComparison:  # noqa: N801 - requirement-ID test class name
    """Verify paired Wilcoxon signed-rank test, ranking, thesis winner rule, and reports."""

    def test_wilcoxon_signed_rank_exact_and_edge_cases(self) -> None:
        # Strongly consistent improvement across 12 items -> W = 0, exact two-sided p = 2 / 2^12
        baseline_mae = [10.0 + i * 0.5 for i in range(12)]
        better_mae = [v - (1.0 + i * 0.1) for i, v in enumerate(baseline_mae)]
        res = wilcoxon_signed_rank_test(better_mae, baseline_mae, alpha=0.05)

        assert res.statistic == pytest.approx(0.0)
        assert res.p_value == pytest.approx(2.0 / (2**12), rel=1e-6)
        assert res.significant is True
        assert res.n_pairs == 12
        assert res.n_nonzero == 12

        # Identical paired errors -> p_value = 1.0, not significant
        same = wilcoxon_signed_rank_test(baseline_mae, baseline_mae, alpha=0.05)
        assert same.p_value == pytest.approx(1.0)
        assert same.significant is False
        assert same.n_nonzero == 0

        # Tied non-zero differences (>20 pairs asymptotic path with tie correction)
        x_ties = [5.0] * 25
        y_ties = [6.0] * 25
        res_ties = wilcoxon_signed_rank_test(x_ties, y_ties, alpha=0.05)
        assert res_ties.p_value < 0.001
        assert res_ties.significant is True

    def test_compare_models_ranking_wilcoxon_and_report_outputs(self, tmp_path: Path) -> None:
        # Build 15 items x 14 horizon days synthetic validation predictions
        rows_naive: list[dict[str, object]] = []
        rows_prophet: list[dict[str, object]] = []
        rows_lgbm: list[dict[str, object]] = []

        for item in range(1, 16):
            family = "GROCERY I" if item <= 8 else "DAIRY"
            for h in range(1, 15):
                y_true = 20.0 + item + h * 0.2
                # Seasonal naive error ~ 4.0; Prophet error ~ 2.5; LightGBM error ~ 1.2
                rows_naive.append(
                    {
                        "item_nbr": item,
                        "family": family,
                        "origin_date": "2017-04-15",
                        "target_date": f"2017-04-{15 + h:02d}",
                        "horizon": h,
                        "y_true": y_true,
                        "y_pred": y_true - (3.5 + 0.1 * item),
                        "is_closed": False,
                    }
                )
                rows_prophet.append(
                    {
                        "item_nbr": item,
                        "family": family,
                        "origin_date": "2017-04-15",
                        "target_date": f"2017-04-{15 + h:02d}",
                        "horizon": h,
                        "y_true": y_true,
                        "y_pred": y_true - (2.2 + 0.05 * item),
                        "is_closed": False,
                    }
                )
                rows_lgbm.append(
                    {
                        "item_nbr": item,
                        "family": family,
                        "origin_date": "2017-04-15",
                        "target_date": f"2017-04-{15 + h:02d}",
                        "horizon": h,
                        "y_true": y_true,
                        "y_pred": y_true - (1.0 + 0.02 * item),
                        "is_closed": False,
                    }
                )

        summary = compare_models(
            {
                "seasonal_naive": pd.DataFrame(rows_naive),
                "prophet": pd.DataFrame(rows_prophet),
                "lightgbm": pd.DataFrame(rows_lgbm),
            },
            timings_by_model={
                "seasonal_naive": {"train_seconds": 0.0, "infer_seconds": 0.02},
                "prophet": {"train_seconds": 12.4, "infer_seconds": 1.1},
                "lightgbm": {"train_seconds": 3.2, "infer_seconds": 0.05},
            },
            output_dir=tmp_path,
        )

        assert summary["winner"] == "lightgbm"
        assert summary["winner_beats_baseline"] is True
        assert [r["model"] for r in summary["ranking"]] == [
            "lightgbm",
            "prophet",
            "seasonal_naive",
        ]
        lgbm_info = summary["models"]["lightgbm"]
        assert lgbm_info["wilcoxon"]["p_value"] < 0.05
        assert lgbm_info["wilcoxon"]["significant"] is True
        assert "horizon_1_7" in lgbm_info["horizon_bands"]
        assert "horizon_8_14" in lgbm_info["horizon_bands"]
        assert set(lgbm_info["by_family"].keys()) == {"GROCERY I", "DAIRY"}

        csv_path = tmp_path / "validation_comparison.csv"
        json_path = tmp_path / "validation_comparison.json"
        assert csv_path.is_file()
        assert json_path.is_file()
        csv_df = pd.read_csv(csv_path)
        assert list(csv_df["model"]) == ["lightgbm", "prophet", "seasonal_naive"]
        assert json.loads(json_path.read_text(encoding="utf-8"))["winner"] == "lightgbm"

    def test_compare_models_fallback_to_baseline_when_rmse_not_beaten(self) -> None:
        # Candidate has slightly lower MAE than baseline, but one huge spike makes RMSE worse
        y_true = [10.0] * 10
        naive_pred = [12.0] * 10  # MAE=2.0, RMSE=2.0
        spiky_pred = [10.5] * 9 + [
            22.0
        ]  # MAE=(4.5+12)/10=1.65 < 2.0, RMSE=sqrt(146.25/10)=3.82 > 2.0

        def _frame(preds: list[float]) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "item_nbr": list(range(1, 11)),
                    "horizon": [1] * 10,
                    "y_true": y_true,
                    "y_pred": preds,
                    "is_closed": [False] * 10,
                }
            )

        summary = compare_models(
            {
                "seasonal_naive": _frame(naive_pred),
                "lightgbm": _frame(spiky_pred),
            }
        )
        assert summary["models"]["lightgbm"]["mae"] < summary["models"]["seasonal_naive"]["mae"]
        assert summary["models"]["lightgbm"]["rmse"] > summary["models"]["seasonal_naive"]["rmse"]
        assert summary["winner"] == "seasonal_naive"
        assert summary["winner_beats_baseline"] is False


class TestO2_FinalEvalGuard:  # noqa: N801 - requirement-ID test class name
    """Prove final_eval refuses accidental execution without --confirm-final-test-eval."""

    def test_final_eval_refuses_without_confirm_flag_and_enforces_one_shot(
        self, tmp_path: Path
    ) -> None:
        df = _make_synthetic_panel(start="2017-05-01", end="2017-08-15", items=(101, 102))
        reports_dir = tmp_path / "reports"
        models_dir = tmp_path / "models"

        # 1. Python API refuses without confirm_final_test_eval=True
        with pytest.raises(FinalEvalGuardError, match="confirm-final-test-eval"):
            run_final_eval(
                df,
                confirm_final_test_eval=False,
                reports_dir=reports_dir,
                models_dir=models_dir,
            )

        # 2. CLI refuses immediately without --confirm-final-test-eval
        with pytest.raises(FinalEvalGuardError, match="confirm-final-test-eval"):
            final_eval_main(["--reports-dir", str(reports_dir)])

        assert not (reports_dir / FINAL_RESULTS_FILENAME).exists()

        # 3. Authorized one-shot run succeeds and writes final_test_results.json + v1 manifest
        record, out_path = run_final_eval(
            df,
            confirm_final_test_eval=True,
            reports_dir=reports_dir,
            models_dir=models_dir,
        )
        assert out_path.is_file()
        assert record["split"] == "test"
        assert record["forced_override"] is False
        assert record["winner"] == "seasonal_naive"
        manifest_path = models_dir / "forecast" / "v1" / "manifest.json"
        assert manifest_path.is_file()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["model_name"] == "seasonal_naive"
        assert manifest["seed"] == 42

        # 4. Second run refused unless force=True
        with pytest.raises(FinalEvalGuardError, match="already exists"):
            run_final_eval(
                df,
                confirm_final_test_eval=True,
                force=False,
                reports_dir=reports_dir,
                models_dir=models_dir,
            )

        # 5. Explicit force=True logs forced_override=True
        forced_record, _ = run_final_eval(
            df,
            confirm_final_test_eval=True,
            force=True,
            reports_dir=reports_dir,
            models_dir=models_dir,
        )
        assert forced_record["forced_override"] is True


class TestO2_GridsAndHelpers:  # noqa: N801 - requirement-ID test class name
    """Verify LightGBM 72-setting grid, Prophet 12-setting grid, holidays, and manifest."""

    def test_lgbm_and_prophet_grids_and_helpers(self) -> None:
        assert len(build_lgbm_param_grid(small_grid=False)) == 72
        assert len(build_lgbm_param_grid(small_grid=True)) == 8
        assert len(build_prophet_param_grid(small_grid=False)) == 12
        assert len(build_prophet_param_grid(small_grid=True)) == 4

        raw_hols = pd.DataFrame(
            [
                {
                    "date": "2017-01-01",
                    "type": "Holiday",
                    "description": "New Year",
                    "transferred": False,
                },
                {
                    "date": "2017-05-01",
                    "type": "Holiday",
                    "description": "Moved",
                    "transferred": True,
                },
                {
                    "date": "2017-05-02",
                    "type": "Transfer",
                    "description": "Observed",
                    "transferred": False,
                },
                {
                    "date": "2017-05-06",
                    "type": "Work Day",
                    "description": "Work",
                    "transferred": False,
                },
            ]
        )
        prophet_hols = build_prophet_holidays(raw_hols)
        assert prophet_hols is not None
        assert list(prophet_hols["holiday"]) == ["New Year", "Observed"]

        manifest = build_forecast_manifest(
            model_name="lightgbm",
            model_version="lgbm-v1",
            seed=42,
            val_mae=1.23,
            val_rmse=2.34,
            best_params={"num_leaves": 31, "learning_rate": 0.05},
            date_ranges={"train": ["2015-01-01", "2017-04-15"]},
            data_hash="abc123",
        )
        assert manifest["model_name"] == "lightgbm"
        assert manifest["model_version"] == "lgbm-v1"
        assert manifest["version"] == "lgbm-v1"
        assert manifest["seed"] == 42
        assert manifest["val_mae"] == pytest.approx(1.23)
        assert manifest["val_rmse"] == pytest.approx(2.34)
        assert "trained_at" in manifest
