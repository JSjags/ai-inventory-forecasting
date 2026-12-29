"""Tests for E09 FastAPI /forecast serving, cold-start rules, and X-Internal-Key auth.

Verifies:
- NFR4 / TC13: missing or wrong X-Internal-Key rejected with 401; valid key returns 200.
- Thesis Section 3.6.1 cold-start stage boundaries:
  - Day 0 (or zero-only <14d) with expected_weekly_sales -> expected_weekly_sales / 7,
    method="expected_weekly", limited_history=True.
  - Day 0 (or zero-only <14d) without positive expected_weekly_sales ->
    values=[], method="needs_more_sales", limited_history=True.
  - 1..6 days of sales -> daily mean, method="average_to_date", limited_history=True.
  - 7..13 days -> seasonal naive (Eq 2.6, m=7), method="seasonal_naive", limited_history=True.
  - 14+ days -> seasonal naive (Eq 2.6, m=7), method="seasonal_naive", limited_history=False.
  - 56+ days (8+ weeks) -> dispatches to loaded trained model when present.
- Zero-sales gap filling (missing calendar dates filled with 0.0).
- Batch ordering preservation and 422 validation on mismatched dates/units.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.forecasting import (
    LoadedForecastModel,
    forecast_product,
    zero_fill_series,
)
from app.main import app
from app.schemas import SalesSeries

client = TestClient(app)
DEFAULT_HEADERS = {"X-Internal-Key": "change-me"}


def _iso_dates(start: date, count: int) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(count)]


class TestNfr4Tc13ForecastAuth:
    """Internal key authentication checks for POST /forecast (NFR4, TC13)."""

    def test_missing_and_wrong_key_return_401_and_valid_key_returns_200(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INTERNAL_API_KEY", "test-secret-key-e09")
        body = {"horizon": 7, "series": []}

        # Missing header -> 401.
        resp_missing = client.post("/forecast", json=body)
        assert resp_missing.status_code == 401

        # Wrong header -> 401 (per docs/api/openapi.ml.yaml).
        resp_wrong = client.post(
            "/forecast",
            headers={"X-Internal-Key": "not-the-right-key"},
            json=body,
        )
        assert resp_wrong.status_code == 401

        # Valid header -> 200.
        resp_ok = client.post(
            "/forecast",
            headers={"X-Internal-Key": "test-secret-key-e09"},
            json=body,
        )
        assert resp_ok.status_code == 200
        data = resp_ok.json()
        assert data["forecasts"] == []
        assert isinstance(data["model_version"], str) and data["model_version"]


class TestFr7ColdStartAndSeasonalNaiveServing:
    """Cold-start stage boundaries and Eq 2.6 seasonal naive serving (thesis 3.6.1)."""

    def test_day_0_with_expected_weekly_sales(self) -> None:
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 9,
                "series": [
                    {
                        "product_id": 1,
                        "dates": [],
                        "units": [],
                        "expected_weekly_sales": 28.0,
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["product_id"] == 1
        assert fc["method"] == "expected_weekly"
        assert fc["limited_history"] is True
        assert fc["values"] == pytest.approx([4.0] * 9)

    def test_zero_only_early_history_uses_expected_weekly_sales(self) -> None:
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 5,
                "series": [
                    {
                        "product_id": 2,
                        "dates": _iso_dates(date(2026, 12, 1), 4),
                        "units": [0.0, 0.0, 0.0, 0.0],
                        "expected_weekly_sales": 28.0,
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["method"] == "expected_weekly"
        assert fc["limited_history"] is True
        assert fc["values"] == pytest.approx([4.0] * 5)

    def test_day_0_without_expected_weekly_sales_returns_needs_more_sales(self) -> None:
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 7,
                "series": [
                    {
                        "product_id": 3,
                        "dates": [],
                        "units": [],
                        "expected_weekly_sales": None,
                    },
                    {
                        "product_id": 31,
                        "dates": _iso_dates(date(2026, 12, 1), 4),
                        "units": [0.0, 0.0, 0.0, 0.0],
                        "expected_weekly_sales": None,
                    },
                    {
                        "product_id": 32,
                        "dates": [],
                        "units": [],
                        "expected_weekly_sales": 0.0,
                    },
                ],
            },
        )
        assert resp.status_code == 200
        forecasts = resp.json()["forecasts"]
        assert len(forecasts) == 3
        for fc in forecasts:
            assert fc["method"] == "needs_more_sales"
            assert fc["limited_history"] is True
            assert fc["values"] == []

    def test_under_7_days_uses_daily_mean_and_limited_history(self) -> None:
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 6,
                "series": [
                    {
                        "product_id": 4,
                        "dates": _iso_dates(date(2026, 12, 1), 4),
                        "units": [2.0, 4.0, 6.0, 8.0],
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["method"] == "average_to_date"
        assert fc["limited_history"] is True
        assert fc["values"] == pytest.approx([5.0] * 6)

    def test_7_to_13_days_uses_seasonal_naive_with_limited_history(self) -> None:
        units = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 9,
                "series": [
                    {
                        "product_id": 5,
                        "dates": _iso_dates(date(2026, 12, 1), len(units)),
                        "units": units,
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["method"] == "seasonal_naive"
        assert fc["limited_history"] is True
        # Last 7 values are [4, 5, 6, 7, 8, 9, 10], then cycle repeats [4, 5].
        assert fc["values"] == pytest.approx([4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 4.0, 5.0])

    def test_14_or_more_days_uses_seasonal_naive_and_limited_history_false(self) -> None:
        # 14 days: week 1 is 1..7, week 2 is 10..16. Eq 2.6 repeats week 2.
        units = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0]
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 10,
                "series": [
                    {
                        "product_id": 6,
                        "dates": _iso_dates(date(2026, 12, 1), 14),
                        "units": units,
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["method"] == "seasonal_naive"
        assert fc["limited_history"] is False
        assert fc["values"] == pytest.approx(
            [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 10.0, 11.0, 12.0]
        )

    def test_zero_sales_gap_filling_treats_missing_dates_as_zero(self) -> None:
        # Dates 1..4 with days 2 and 3 omitted -> dense series [8.0, 0.0, 0.0, 4.0], mean = 3.0.
        dense = zero_fill_series(
            [date(2026, 12, 1), date(2026, 12, 4)],
            [8.0, 4.0],
        )
        assert dense == [8.0, 0.0, 0.0, 4.0]

        # Across 14 calendar days with gaps inside the final 7 days:
        # Days 1..14, with only day 1 (=5.0), day 8 (=7.0), day 14 (=14.0) recorded.
        # Final 7 days (days 8..14) must be [7, 0, 0, 0, 0, 0, 14].
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 7,
                "series": [
                    {
                        "product_id": 7,
                        "dates": ["2026-12-01", "2026-12-08", "2026-12-14"],
                        "units": [5.0, 7.0, 14.0],
                    }
                ],
            },
        )
        assert resp.status_code == 200
        fc = resp.json()["forecasts"][0]
        assert fc["method"] == "seasonal_naive"
        assert fc["limited_history"] is False
        assert fc["values"] == pytest.approx([7.0, 0.0, 0.0, 0.0, 0.0, 0.0, 14.0])

    def test_batch_preserves_order_and_mismatched_lengths_return_422(self) -> None:
        resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 3,
                "series": [
                    {
                        "product_id": 30,
                        "dates": [],
                        "units": [],
                        "expected_weekly_sales": 14.0,
                    },
                    {
                        "product_id": 10,
                        "dates": _iso_dates(date(2026, 12, 1), 2),
                        "units": [6.0, 4.0],
                    },
                    {
                        "product_id": 20,
                        "dates": _iso_dates(date(2026, 12, 1), 14),
                        "units": [float(i + 1) for i in range(14)],
                    },
                ],
            },
        )
        assert resp.status_code == 200
        forecasts = resp.json()["forecasts"]
        assert [f["product_id"] for f in forecasts] == [30, 10, 20]
        assert [f["method"] for f in forecasts] == [
            "expected_weekly",
            "average_to_date",
            "seasonal_naive",
        ]

        # Mismatched dates vs units length -> 422.
        bad = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={
                "horizon": 3,
                "series": [
                    {
                        "product_id": 99,
                        "dates": ["2026-12-01", "2026-12-02"],
                        "units": [5.0],
                    }
                ],
            },
        )
        assert bad.status_code == 422

    def test_8_week_series_dispatches_to_loaded_model_and_manifest_version(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Direct unit test of >=56-day dispatch to a loaded trained model.
        start = date(2026, 10, 1)
        series_56 = SalesSeries(
            product_id=88,
            dates=[start + timedelta(days=i) for i in range(56)],
            units=[3.0] * 56,
        )
        stub_model = LoadedForecastModel(
            version="lightgbm-v1",
            method="lightgbm",
            predict=lambda hist, h: [9.5] * h,
        )
        fc = forecast_product(series_56, 4, trained_model=stub_model)
        assert fc.method == "lightgbm"
        assert fc.limited_history is False
        assert fc.values == pytest.approx([9.5] * 4)

        # Manifest discovery under MODELS_DIR reflects in /health and /forecast.
        manifest_dir = tmp_path / "forecast" / "v1"
        manifest_dir.mkdir(parents=True)
        (manifest_dir / "manifest.json").write_text(
            json.dumps({"version": "lightgbm-v1", "model_type": "lightgbm"}),
            encoding="utf-8",
        )
        monkeypatch.setenv("MODELS_DIR", str(tmp_path))

        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {"status": "ok", "models": {"forecast": "lightgbm-v1"}}

        fc_resp = client.post(
            "/forecast",
            headers=DEFAULT_HEADERS,
            json={"horizon": 3, "series": []},
        )
        assert fc_resp.status_code == 200
        assert fc_resp.json()["model_version"] == "lightgbm-v1"
