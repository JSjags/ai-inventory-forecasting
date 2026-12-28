"""Unit tests for E13 usability SUS scorer, E14 Chapter 4 report builder, and E07 notebook.

Covers:
- TestO5_TC14_SUSScoringAndConfidenceInterval: Equation 3.10 scoring on known
  vectors, exact 95% Student's t confidence interval for n=6, Objective 5 >= 68
  pass/fail flag, privacy PII header rejection, task completion/timing tables,
  and CLI execution.
- TestE14_ReportBuilderGeneratesTablesAndSVG: ``build_report(reports_dir, out_dir)``
  generating ``chapter4_summary.md``, ``table_3_11_functional.tex``, LaTeX/CSV
  tables, pure-SVG stock-over-time chart, partial-input graceful degradation,
  and E07 thin Colab/Kaggle notebook structure.
"""

from __future__ import annotations

import csv
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from pipelines.report import build_report
from pipelines.report.__main__ import main as report_cli_main
from pipelines.usability.sus import (
    PrivacyViolationError,
    analyze_usability_csv,
    check_no_pii_headers,
    compute_sus_score,
    student_t_critical_95,
    summarize_sus_scores,
)
from pipelines.usability.sus import main as sus_cli_main

ML_ROOT = Path(__file__).resolve().parent.parent


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


class TestO5_TC14_SUSScoringAndConfidenceInterval:  # noqa: N801
    """Objective 5 / TC14: Equation 3.10 SUS scoring, 95% t-CI, and PII guard."""

    @pytest.mark.parametrize(
        ("responses", "expected"),
        [
            ([5, 1, 5, 1, 5, 1, 5, 1, 5, 1], 100.0),
            ([1, 5, 1, 5, 1, 5, 1, 5, 1, 5], 0.0),
            ([3] * 10, 50.0),
            ([5] * 10, 50.0),
            ([1] * 10, 50.0),
            ([4, 2, 5, 1, 4, 2, 5, 2, 4, 1], 85.0),
            ([4, 2, 4, 2, 4, 2, 4, 2, 4, 2], 75.0),
        ],
    )
    def test_eq_3_10_known_sus_vectors(
        self,
        responses: list[int],
        expected: float,
    ) -> None:
        assert compute_sus_score(responses) == pytest.approx(expected, abs=1e-9)

    def test_eq_3_10_rejects_invalid_responses(self) -> None:
        with pytest.raises(ValueError, match="exactly 10"):
            compute_sus_score([3] * 9)
        with pytest.raises(ValueError, match="1..5"):
            compute_sus_score([6, 1, 5, 1, 5, 1, 5, 1, 5, 1])
        with pytest.raises(ValueError, match="1..5"):
            compute_sus_score([0, 1, 5, 1, 5, 1, 5, 1, 5, 1])
        with pytest.raises(ValueError, match="1..5"):
            compute_sus_score([3.5, 3, 3, 3, 3, 3, 3, 3, 3, 3])

    def test_95_percent_t_ci_for_n_equals_6(self) -> None:
        scores = [72.5, 80.0, 67.5, 85.0, 77.5, 70.0]
        summary = summarize_sus_scores(scores)

        arr = np.asarray(scores, dtype=np.float64)
        expected_mean = float(np.mean(arr))
        expected_std = float(np.std(arr, ddof=1))
        expected_t = 2.570582  # t_{0.975, df=5}
        expected_hw = expected_t * expected_std / math.sqrt(6)

        assert summary["n"] == 6
        assert summary["df"] == 5
        assert summary["mean"] == pytest.approx(expected_mean, abs=1e-6)
        assert summary["std"] == pytest.approx(expected_std, abs=1e-6)
        assert summary["t_critical_95"] == pytest.approx(expected_t, abs=1e-5)
        assert summary["ci_95_lower"] == pytest.approx(expected_mean - expected_hw, abs=1e-4)
        assert summary["ci_95_upper"] == pytest.approx(expected_mean + expected_hw, abs=1e-4)
        assert summary["min"] == pytest.approx(67.5)
        assert summary["max"] == pytest.approx(85.0)
        assert summary["meets_objective_5"] is True

    def test_student_t_critical_values_table_and_large_df(self) -> None:
        assert student_t_critical_95(1) == pytest.approx(12.706205, abs=1e-5)
        assert student_t_critical_95(5) == pytest.approx(2.570582, abs=1e-5)
        assert student_t_critical_95(30) == pytest.approx(2.042272, abs=1e-5)
        # df > 30 fallback should be close to 1.984 for df=100
        assert student_t_critical_95(100) == pytest.approx(1.98397, abs=1e-3)

    @pytest.mark.parametrize(
        ("scores", "expected_pass"),
        [
            ([68.0, 68.0, 68.0], True),
            ([70.0, 72.5, 75.0], True),
            ([67.5, 67.5, 67.5], False),
            ([60.0, 65.0, 70.0], False),
        ],
    )
    def test_objective_5_threshold_flag(
        self,
        scores: list[float],
        expected_pass: bool,
    ) -> None:
        summary = summarize_sus_scores(scores)
        assert summary["meets_objective_5"] is expected_pass

    @pytest.mark.parametrize(
        "bad_header",
        ["name", "Name", "full_name", "phone", "phone_number", "email", "address", "shop_address"],
    )
    def test_privacy_guard_rejects_pii_columns(self, bad_header: str, tmp_path: Path) -> None:
        with pytest.raises(PrivacyViolationError):
            check_no_pii_headers(["participant_code", bad_header, "q1"])

        csv_path = _write_csv(
            tmp_path / "bad_participants.csv",
            ["participant_code", bad_header, *(f"q{i}" for i in range(1, 11))],
            [
                {
                    "participant_code": "P01",
                    bad_header: "redacted",
                    **{f"q{i}": 3 for i in range(1, 11)},
                }
            ],
        )
        with pytest.raises(PrivacyViolationError):
            analyze_usability_csv(csv_path)

    def test_csv_analysis_task_table_and_cli(self, tmp_path: Path) -> None:
        fieldnames = [
            "participant_code",
            "task1_completed",
            "task1_time_s",
            "task2_completed",
            "task2_time_s",
            "task3_completed",
            "task3_time_s",
            "task4_completed",
            "task4_time_s",
            *(f"q{i}" for i in range(1, 11)),
        ]
        rows: list[dict[str, object]] = [
            {
                "participant_code": "P01",
                "task1_completed": "true",
                "task1_time_s": "40",
                "task2_completed": "true",
                "task2_time_s": "30",
                "task3_completed": "true",
                "task3_time_s": "25",
                "task4_completed": "true",
                "task4_time_s": "20",
                **{f"q{i}": (5 if i % 2 == 1 else 1) for i in range(1, 11)},  # 100.0
            },
            {
                "participant_code": "P02",
                "task1_completed": "true",
                "task1_time_s": "50",
                "task2_completed": "false",
                "task2_time_s": "90",
                "task3_completed": "true",
                "task3_time_s": "35",
                "task4_completed": "true",
                "task4_time_s": "30",
                **{f"q{i}": 3 for i in range(1, 11)},  # 50.0
            },
            {
                "participant_code": "P03",
                "task1_completed": "true",
                "task1_time_s": "45",
                "task2_completed": "true",
                "task2_time_s": "36",
                "task3_completed": "true",
                "task3_time_s": "30",
                "task4_completed": "true",
                "task4_time_s": "25",
                **{f"q{i}": (4 if i % 2 == 1 else 2) for i in range(1, 11)},  # 75.0
            },
        ]
        csv_path = _write_csv(tmp_path / "participants.csv", fieldnames, rows)
        out_json = tmp_path / "sus_out.json"

        rc = sus_cli_main(["--input", str(csv_path), "--out", str(out_json)])
        assert rc == 0
        assert out_json.is_file()

        payload = json.loads(out_json.read_text(encoding="utf-8"))
        assert payload["sus"]["n"] == 3
        assert payload["sus"]["mean"] == pytest.approx(75.0)
        assert payload["sus"]["meets_objective_5"] is True

        tasks_by_id = {t["task_id"]: t for t in payload["tasks"]}
        assert tasks_by_id["task1"]["completion_rate"] == pytest.approx(1.0)
        assert tasks_by_id["task1"]["median_time_s"] == pytest.approx(45.0)
        assert tasks_by_id["task1"]["mean_time_s"] == pytest.approx(45.0)
        assert tasks_by_id["task2"]["completion_rate"] == pytest.approx(2.0 / 3.0)
        assert tasks_by_id["task2"]["median_time_s"] == pytest.approx(36.0)


class TestE14_ReportBuilderGeneratesTablesAndSVG:  # noqa: N801
    """E14-S1: Chapter 4 report generator (Markdown, CSV, LaTeX, pure SVG)."""

    def _seed_core_subset(self, reports_dir: Path) -> None:
        # 1. Functional results CSV (Table 3.11)
        _write_csv(
            reports_dir / "tests" / "functional_results.csv",
            ["id", "scenario", "expected", "actual", "status"],
            [
                {
                    "id": "TC1",
                    "scenario": "Pidgin sale note: 4 pack Peak milk, ₦2,500 each",
                    "expected": "Draft shows Peak milk, 4, pack, ₦2,500",
                    "actual": "All fields matched; nothing saved before confirm",
                    "status": "PASS",
                },
                {
                    "id": "TC7",
                    "scenario": "Sale of 10 packs with stock 6",
                    "expected": "422 rejected; stock >= 0",
                    "actual": "422 returned; stock remained 6",
                    "status": "PASS",
                },
                {
                    "id": "TC13",
                    "scenario": "/extract without X-Internal-Key",
                    "expected": "401 Unauthorized",
                    "actual": "401 Unauthorized",
                    "status": "PASS",
                },
            ],
        )

        # 2. Usability participants CSV (codes only)
        _write_csv(
            reports_dir / "usability" / "participants.csv",
            [
                "participant_code",
                "task1_completed",
                "task1_time_s",
                "task2_completed",
                "task2_time_s",
                "task3_completed",
                "task3_time_s",
                "task4_completed",
                "task4_time_s",
                *(f"q{i}" for i in range(1, 11)),
            ],
            [
                {
                    "participant_code": f"P0{idx}",
                    "task1_completed": "true",
                    "task1_time_s": str(30 + idx * 5),
                    "task2_completed": "true",
                    "task2_time_s": str(25 + idx * 4),
                    "task3_completed": "true",
                    "task3_time_s": str(20 + idx * 3),
                    "task4_completed": "true",
                    "task4_time_s": str(15 + idx * 2),
                    **{f"q{i}": (4 if i % 2 == 1 else 2) for i in range(1, 11)},
                }
                for idx in range(1, 6)
            ],
        )

        # 3. Simulation log CSV (2 items, 2 policies, 6 days)
        sim_rows: list[dict[str, object]] = []
        for policy in ("restock_module", "naive_s7"):
            for item_nbr in (1001, 1002):
                stock = 20.0
                for day in range(6):
                    demand = 5.0
                    met = min(stock, demand)
                    lost = demand - met
                    stockout = lost > 0
                    stock = max(0.0, stock - met)
                    order = 15 if (policy == "restock_module" and day == 2) else 0
                    if policy == "restock_module" and day == 4:
                        stock += 15.0
                    on_order_end = (
                        15.0 if (policy == "restock_module" and day in (2, 3)) else 0.0
                    )
                    sim_rows.append(
                        {
                            "scenario": "base",
                            "policy": policy,
                            "item_nbr": item_nbr,
                            "day_index": day,
                            "date": f"2017-06-{16 + day:02d}",
                            "starting_stock": stock + met,
                            "arrivals": 15.0 if (policy == "restock_module" and day == 4) else 0.0,
                            "demand": demand,
                            "met_demand": met,
                            "lost_sales": lost,
                            "stockout": str(stockout).lower(),
                            "ending_stock": stock,
                            "on_order_end": on_order_end,
                            "stock_position_end": stock,
                            "order_placed": order,
                            "actual_lead_time": 2 if order > 0 else 0,
                            "reorder_point": 14.0,
                        }
                    )
        _write_csv(
            reports_dir / "simulation" / "log.csv",
            list(sim_rows[0].keys()),
            sim_rows,
        )

    def test_build_report_subset_generates_summary_tex_and_valid_svg(
        self,
        tmp_path: Path,
    ) -> None:
        reports_dir = tmp_path / "reports"
        out_dir = tmp_path / "out"
        self._seed_core_subset(reports_dir)

        manifest = build_report(reports_dir, out_dir)

        summary_md = out_dir / "chapter4_summary.md"
        table_tex = out_dir / "table_3_11_functional.tex"
        sim_svg = out_dir / "figure_o4_stock_over_time.svg"
        sus_tex = out_dir / "table_o5_sus.tex"

        assert summary_md.is_file()
        assert table_tex.is_file()
        assert sim_svg.is_file()
        assert sus_tex.is_file()

        md_text = summary_md.read_text(encoding="utf-8")
        assert "3 / 3 (100.00%)" in md_text
        assert "75.00" in md_text  # SUS mean from P01..P05
        assert "figure_o4_stock_over_time.svg" in md_text
        # Missing forecast and extraction inputs must degrade gracefully
        assert "[Pending execution]" in md_text
        assert manifest["sections"]["forecast"]["status"] == "pending"
        assert manifest["sections"]["extraction"]["status"] == "pending"
        assert manifest["sections"]["functional"]["status"] == "available"
        assert manifest["sections"]["simulation"]["status"] == "available"
        assert manifest["sections"]["usability"]["status"] == "available"

        tex_text = table_tex.read_text(encoding="utf-8")
        assert r"\begin{tabular}" in tex_text
        assert "TC1" in tex_text
        assert "100.00" in tex_text

        svg_text = sim_svg.read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)  # noqa: S314 - trusted SVG generated in-memory
        assert root.tag.endswith("svg")
        assert "<polyline" in svg_text
        assert "restock_module" in svg_text
        assert "naive_s7" in svg_text

    def test_build_report_with_all_objectives_and_cli(self, tmp_path: Path) -> None:
        reports_dir = tmp_path / "reports"
        out_dir = tmp_path / "out_full"
        self._seed_core_subset(reports_dir)

        # Add forecast final_test_results.json
        (reports_dir / "forecast").mkdir(parents=True, exist_ok=True)
        (reports_dir / "forecast" / "final_test_results.json").write_text(
            json.dumps(
                {
                    "split": "test",
                    "winner": "lightgbm",
                    "winner_reason": "Lower MAE and RMSE than seasonal_naive.",
                    "comparison": {
                        "winner": "lightgbm",
                        "winner_reason": "Lower MAE and RMSE than seasonal_naive.",
                        "ranking": [
                            {
                                "model": "lightgbm",
                                "mae": 2.15,
                                "rmse": 3.40,
                                "mae_vs_baseline_pct": -14.0,
                                "rmse_vs_baseline_pct": -10.5,
                                "wilcoxon_statistic": 120.0,
                                "wilcoxon_p_value": 0.0021,
                                "wilcoxon_significant": True,
                            },
                            {
                                "model": "seasonal_naive",
                                "mae": 2.50,
                                "rmse": 3.80,
                                "mae_vs_baseline_pct": 0.0,
                                "rmse_vs_baseline_pct": 0.0,
                                "wilcoxon_statistic": None,
                                "wilcoxon_p_value": None,
                                "wilcoxon_significant": None,
                            },
                        ],
                        "models": {
                            "lightgbm": {
                                "horizon_bands": {
                                    "days_1_7": {"mae": 2.0, "rmse": 3.1, "n_evaluated": 700},
                                    "days_8_14": {"mae": 2.3, "rmse": 3.7, "n_evaluated": 700},
                                },
                                "by_family": {
                                    "BEVERAGES": {"mae": 1.9, "rmse": 2.8, "n_evaluated": 400},
                                },
                            }
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

        # Add annotation/agreement.json and extraction/scores.json
        (reports_dir / "annotation").mkdir(parents=True, exist_ok=True)
        (reports_dir / "annotation" / "agreement.json").write_text(
            json.dumps(
                {
                    "n_notes_compared": 100,
                    "n_tokens_compared": 950,
                    "token_kappa": 0.87,
                    "entity_kappa": 0.85,
                    "entity_f1": 0.89,
                    "threshold": 0.80,
                    "meets_threshold": True,
                }
            ),
            encoding="utf-8",
        )
        (reports_dir / "extraction").mkdir(parents=True, exist_ok=True)
        (reports_dir / "extraction" / "scores.json").write_text(
            json.dumps(
                {
                    "model_name": "afroxlmr",
                    "n_notes": 75,
                    "overall": {"precision": 0.91, "recall": 0.89, "f1": 0.90},
                    "per_entity": {
                        "ITEM": {"precision": 0.92, "recall": 0.90, "f1": 0.91, "support": 80}
                    },
                    "per_language": {
                        "pcm": {"n_notes": 35, "precision": 0.89, "recall": 0.88, "f1": 0.885}
                    },
                    "per_source": {
                        "collected": {"n_notes": 25, "precision": 0.88, "recall": 0.86, "f1": 0.87}
                    },
                    "latency": {"median_ms": 85.2, "p95_ms": 142.5},
                    "c1000_usd": 0.0012,
                }
            ),
            encoding="utf-8",
        )

        rc = report_cli_main(["--reports-dir", str(reports_dir), "--out-dir", str(out_dir)])
        assert rc == 0
        md_text = (out_dir / "chapter4_summary.md").read_text(encoding="utf-8")
        assert "[Pending execution]" not in md_text
        assert "lightgbm" in md_text
        assert "afroxlmr" in md_text
        assert "0.8700" in md_text
        assert (out_dir / "table_o2_forecast_horizon.tex").is_file()
        assert (out_dir / "table_o2_forecast_family.tex").is_file()
        assert (out_dir / "table_o3_extraction_entity.tex").is_file()

    def test_build_report_empty_reports_dir_succeeds_cleanly(self, tmp_path: Path) -> None:
        empty_reports = tmp_path / "empty_reports"
        out_dir = tmp_path / "empty_out"
        empty_reports.mkdir()

        manifest = build_report(empty_reports, out_dir)
        md_text = (out_dir / "chapter4_summary.md").read_text(encoding="utf-8")
        assert md_text.count("[Pending execution]") >= 5
        assert all(info["status"] == "pending" for info in manifest["sections"].values())

    def test_e07_notebook_and_e13_task_script_artefacts_valid(self) -> None:
        nb_path = ML_ROOT / "notebooks" / "train_afroxlmr.ipynb"
        assert nb_path.is_file()
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        assert nb["nbformat"] == 4
        assert nb["nbformat_minor"] == 5
        all_source = "\n".join("".join(cell["source"]) for cell in nb["cells"])
        assert "pipelines.extraction.train" in all_source
        assert "pipelines.extraction.score" in all_source
        assert "AutoModelForTokenClassification" not in all_source

        script_path = ML_ROOT / "data" / "usability" / "TASK_SCRIPT_AND_SUS.md"
        assert script_path.is_file()
        script_text = script_path.read_text(encoding="utf-8")
        for expected_phrase in (
            "Task 1",
            "Task 2",
            "Task 3",
            "Task 4",
            "P01",
            "P10",
            "System Usability Scale (SUS)",
            "I think that I would like to use this system frequently.",
            "I needed to learn a lot of things before I could get going with this system.",
        ):
            assert expected_phrase in script_text
