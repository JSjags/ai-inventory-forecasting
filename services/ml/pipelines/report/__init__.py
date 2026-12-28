"""Chapter 4 thesis artefact report builder (E14-S1, thesis Section 3.7.5).

Rebuilds Markdown, CSV, LaTeX, and pure-SVG figures from saved experiment
outputs under ``--reports-dir`` into ``--out-dir`` with zero external plotting
dependencies:
- Objective 1: ``tests/functional_results.csv`` -> Thesis Table 3.11
  (Markdown, CSV, ``table_3_11_functional.tex``) with pass rate.
- Objective 2: ``forecast/validation_comparison.csv`` / ``.json`` and
  ``forecast/final_test_results.json`` -> MAE/RMSE, horizon-band, family,
  and paired Wilcoxon tables.
- Objective 3: ``extraction/scores*.json`` & ``annotation/agreement.json`` ->
  micro/per-entity/per-language/per-source F1, ``C_1000`` cost, latency,
  and Cohen's kappa tables.
- Objective 4: ``simulation/log.csv`` -> fill-rate, stockout-rate, avg stock,
  and orders/item comparison table + pure-SVG stock-over-time chart.
- Objective 5: ``usability/participants.csv`` -> Equation 3.10 SUS scores,
  95% Student's t CI, and per-task completion/timing table.
- Combines everything into ``chapter4_summary.md``, flagging any not-yet-run
  experiment inputs as ``[Pending execution]``.
"""

from __future__ import annotations

import csv
import html
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from pipelines.usability.sus import analyze_usability_csv

_PASS_STATUSES: frozenset[str] = frozenset({"pass", "passed", "ok", "true", "1", "yes"})
_SVG_COLORS: tuple[str, ...] = ("#1d4ed8", "#dc2626", "#059669", "#7c3aed", "#d97706")


def _fmt_float(value: Any, digits: int = 4) -> str:
    if value is None or value == "":
        return "N/A"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if np.isnan(num):
        return "N/A"
    return f"{num:.{digits}f}"


def _fmt_pct(value: Any, digits: int = 2) -> str:
    if value is None or value == "":
        return "N/A"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if np.isnan(num):
        return "N/A"
    return f"{num:.{digits}f}%"


def _escape_latex(text: Any) -> str:
    raw = str(text)
    replacements = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
        ("₦", "NGN "),
        ("±", r"$\pm$"),
        ("≥", r"$\ge$"),
        ("≤", r"$\le$"),
    )
    out = raw
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out


def _escape_md_cell(text: Any) -> str:
    return str(text).replace("|", r"\|").replace("\n", " ").strip()


def _render_markdown_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    header_line = "| " + " | ".join(_escape_md_cell(h) for h in headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = [
        "| " + " | ".join(_escape_md_cell(cell) for cell in row) + " |" for row in rows
    ]
    return "\n".join([header_line, sep_line, *body_lines])


def _render_latex_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    caption: str,
    label: str,
    col_spec: str | None = None,
) -> str:
    spec = col_spec or ("l" * len(headers))
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        f"\\caption{{{_escape_latex(caption)}}}",
        f"\\label{{{label}}}",
        f"\\begin{{tabular}}{{{spec}}}",
        r"\toprule",
        " & ".join(f"\\textbf{{{_escape_latex(h)}}}" for h in headers) + r" \\",
        r"\midrule",
    ]
    for row in rows:
        lines.append(" & ".join(_escape_latex(c) for c in row) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])
    return "\n".join(lines)


def _write_csv(path: Path, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for row in rows:
            writer.writerow(row)
    return path


def _read_csv_dicts(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return [
            {str(k).strip(): str(v or "").strip() for k, v in row.items() if k is not None}
            for row in reader
            if any(str(v or "").strip() for v in row.values())
        ]


def _pick_key(row: Mapping[str, Any], candidates: Sequence[str], default: str = "") -> str:
    lowered = {k.strip().lower(): v for k, v in row.items()}
    for cand in candidates:
        if cand in lowered and str(lowered[cand]).strip() != "":
            return str(lowered[cand]).strip()
    return default


def _build_functional_section(reports_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Objective 1: build Thesis Table 3.11 from ``tests/functional_results.csv``."""
    csv_path = reports_dir / "tests" / "functional_results.csv"
    if not csv_path.is_file():
        return {
            "status": "pending",
            "markdown": (
                "[Pending execution] — expected `reports/tests/functional_results.csv` "
                "(Thesis Table 3.11 functional test record)."
            ),
            "files": [],
        }

    raw_rows = _read_csv_dicts(csv_path)
    headers = ["ID", "Scenario", "Expected", "Actual", "Status"]
    table_rows: list[list[str]] = []
    passed = 0

    for idx, row in enumerate(raw_rows, start=1):
        tc_id = _pick_key(row, ("id", "test_id", "tc_id", "case_id"), f"TC{idx}")
        scenario = _pick_key(row, ("scenario", "description", "test_case"), "")
        expected = _pick_key(row, ("expected", "expected_result"), "")
        actual = _pick_key(row, ("actual", "actual_result"), "")
        raw_status = _pick_key(row, ("status", "result", "passed"), "FAIL")
        is_pass = raw_status.strip().lower() in _PASS_STATUSES
        if is_pass:
            passed += 1
        status_label = "PASS" if is_pass else "FAIL"
        table_rows.append([tc_id, scenario, expected, actual, status_label])

    total = len(table_rows)
    pass_rate = (passed / total * 100.0) if total > 0 else 0.0

    md_table = _render_markdown_table(headers, table_rows)
    summary_line = (
        f"**Functional test pass rate:** {passed} / {total} ({pass_rate:.2f}%) "
        f"(formula: `passed / total * 100`)."
    )
    md_full = f"{md_table}\n\n{summary_line}"

    out_csv = _write_csv(out_dir / "table_3_11_functional.csv", headers, table_rows)
    out_md = out_dir / "table_3_11_functional.md"
    out_md.write_text(md_full + "\n", encoding="utf-8")

    tex_content = _render_latex_table(
        headers,
        table_rows,
        caption=(
            f"Functional Test Results (Thesis Table 3.11) — "
            f"Pass Rate: {passed}/{total} ({pass_rate:.2f}%)"
        ),
        label="tab:table_3_11_functional",
        col_spec="llp{4cm}p{4cm}l",
    )
    out_tex = out_dir / "table_3_11_functional.tex"
    out_tex.write_text(tex_content, encoding="utf-8")

    return {
        "status": "available",
        "passed": passed,
        "total": total,
        "pass_rate_pct": pass_rate,
        "markdown": md_full,
        "files": [str(out_csv), str(out_md), str(out_tex)],
    }


def _build_forecast_section(reports_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Objective 2: build forecasting MAE/RMSE, horizon-band, family, and Wilcoxon tables."""
    forecast_dir = reports_dir / "forecast"
    final_json_path = forecast_dir / "final_test_results.json"
    val_json_path = forecast_dir / "validation_comparison.json"
    val_csv_path = forecast_dir / "validation_comparison.csv"
    test_csv_path = forecast_dir / "test_comparison.csv"

    comparison_obj: dict[str, Any] | None = None
    split_label = "validation"
    source_files: list[str] = []

    if final_json_path.is_file():
        final_payload = json.loads(final_json_path.read_text(encoding="utf-8"))
        comparison_obj = final_payload.get("comparison", final_payload)
        split_label = str(final_payload.get("split", "test"))
        source_files.append(str(final_json_path))
    elif val_json_path.is_file():
        comparison_obj = json.loads(val_json_path.read_text(encoding="utf-8"))
        split_label = "validation"
        source_files.append(str(val_json_path))

    csv_fallback: Path | None = None
    if comparison_obj is None:
        if test_csv_path.is_file():
            csv_fallback = test_csv_path
            split_label = "test"
        elif val_csv_path.is_file():
            csv_fallback = val_csv_path
            split_label = "validation"

    if comparison_obj is None and csv_fallback is None:
        return {
            "status": "pending",
            "markdown": (
                "[Pending execution] — expected `reports/forecast/validation_comparison.csv` "
                "or `reports/forecast/final_test_results.json`."
            ),
            "files": [],
        }

    generated_files: list[str] = []
    md_parts: list[str] = []

    overall_headers = [
        "Model",
        "MAE (Eq 2.4)",
        "RMSE (Eq 2.5)",
        "MAE vs Baseline",
        "RMSE vs Baseline",
        "Wilcoxon W",
        "Wilcoxon p",
        "Significant (alpha=0.05)",
    ]
    overall_rows: list[list[str]] = []

    models_detail: Mapping[str, Any] = {}
    winner_line = ""

    if comparison_obj is not None:
        ranking = list(comparison_obj.get("ranking", []))
        models_detail = comparison_obj.get("models", {})
        if not ranking and models_detail:
            ranking = list(models_detail.values())
        for row in ranking:
            sig = row.get("wilcoxon_significant")
            sig_str = "N/A" if sig is None else ("Yes" if bool(sig) else "No")
            overall_rows.append(
                [
                    str(row.get("model", "")),
                    _fmt_float(row.get("mae"), 4),
                    _fmt_float(row.get("rmse"), 4),
                    _fmt_pct(row.get("mae_vs_baseline_pct"), 2),
                    _fmt_pct(row.get("rmse_vs_baseline_pct"), 2),
                    _fmt_float(row.get("wilcoxon_statistic"), 2),
                    _fmt_float(row.get("wilcoxon_p_value"), 4),
                    sig_str,
                ]
            )
        winner = comparison_obj.get("winner")
        reason = comparison_obj.get("winner_reason")
        if winner:
            winner_line = f"**Selected model ({split_label}):** `{winner}`" + (
                f" — {reason}" if reason else "."
            )
    elif csv_fallback is not None:
        for row in _read_csv_dicts(csv_fallback):
            overall_rows.append(
                [
                    _pick_key(row, ("model", "model_name"), "unknown"),
                    _fmt_float(_pick_key(row, ("mae",), ""), 4),
                    _fmt_float(_pick_key(row, ("rmse",), ""), 4),
                    _fmt_pct(_pick_key(row, ("mae_vs_baseline_pct",), ""), 2),
                    _fmt_pct(_pick_key(row, ("rmse_vs_baseline_pct",), ""), 2),
                    _fmt_float(_pick_key(row, ("wilcoxon_statistic",), ""), 2),
                    _fmt_float(_pick_key(row, ("wilcoxon_p_value",), ""), 4),
                    _pick_key(row, ("wilcoxon_significant",), "N/A") or "N/A",
                ]
            )

    out_csv = _write_csv(out_dir / "table_o2_forecast_overall.csv", overall_headers, overall_rows)
    out_tex = out_dir / "table_o2_forecast_overall.tex"
    out_tex.write_text(
        _render_latex_table(
            overall_headers,
            overall_rows,
            caption=f"Forecasting Comparison ({split_label.title()} Split, Objective 2)",
            label="tab:o2_forecast_overall",
            col_spec="lrrrrrrl",
        ),
        encoding="utf-8",
    )
    generated_files.extend([str(out_csv), str(out_tex)])

    md_parts.append(f"### Overall Accuracy & Wilcoxon Test ({split_label.title()} Split)\n")
    md_parts.append(_render_markdown_table(overall_headers, overall_rows))
    if winner_line:
        md_parts.append("\n" + winner_line)

    # Horizon bands table (if present in JSON)
    horizon_rows: list[list[str]] = []
    for model_name in sorted(models_detail.keys()):
        bands = models_detail[model_name].get("horizon_bands", {})
        if isinstance(bands, Mapping):
            for band_name in sorted(bands.keys()):
                b_metrics = bands[band_name]
                horizon_rows.append(
                    [
                        model_name,
                        str(band_name),
                        _fmt_float(b_metrics.get("mae"), 4),
                        _fmt_float(b_metrics.get("rmse"), 4),
                        str(b_metrics.get("n_evaluated", "")),
                    ]
                )

    if horizon_rows:
        h_headers = ["Model", "Horizon Band", "MAE", "RMSE", "N Evaluated"]
        h_csv = _write_csv(out_dir / "table_o2_forecast_horizon.csv", h_headers, horizon_rows)
        h_tex = out_dir / "table_o2_forecast_horizon.tex"
        h_tex.write_text(
            _render_latex_table(
                h_headers,
                horizon_rows,
                caption="Forecasting Accuracy by Horizon Band (Days 1-7 vs 8-14)",
                label="tab:o2_forecast_horizon",
                col_spec="llrrr",
            ),
            encoding="utf-8",
        )
        generated_files.extend([str(h_csv), str(h_tex)])
        md_parts.append("\n### Accuracy by Horizon Band\n")
        md_parts.append(_render_markdown_table(h_headers, horizon_rows))

    # Product family breakdown table (if present in JSON)
    family_rows: list[list[str]] = []
    for model_name in sorted(models_detail.keys()):
        fams = models_detail[model_name].get("by_family", {})
        if isinstance(fams, Mapping):
            for fam_name in sorted(fams.keys()):
                f_metrics = fams[fam_name]
                family_rows.append(
                    [
                        model_name,
                        str(fam_name),
                        _fmt_float(f_metrics.get("mae"), 4),
                        _fmt_float(f_metrics.get("rmse"), 4),
                        str(f_metrics.get("n_evaluated", "")),
                    ]
                )

    if family_rows:
        f_headers = ["Model", "Product Family", "MAE", "RMSE", "N Evaluated"]
        f_csv = _write_csv(out_dir / "table_o2_forecast_family.csv", f_headers, family_rows)
        f_tex = out_dir / "table_o2_forecast_family.tex"
        f_tex.write_text(
            _render_latex_table(
                f_headers,
                family_rows,
                caption="Forecasting Accuracy by Product Family",
                label="tab:o2_forecast_family",
                col_spec="llrrr",
            ),
            encoding="utf-8",
        )
        generated_files.extend([str(f_csv), str(f_tex)])
        md_parts.append("\n### Accuracy by Product Family\n")
        md_parts.append(_render_markdown_table(f_headers, family_rows))

    return {
        "status": "available",
        "split": split_label,
        "markdown": "\n".join(md_parts),
        "files": generated_files,
    }


def _normalize_extraction_score_entries(payload: Any) -> list[dict[str, Any]]:
    """Accept single-model score dict, list of score dicts, or ``{model: score_dict}`` map."""
    if isinstance(payload, list):
        return [dict(item) for item in payload if isinstance(item, Mapping)]
    if not isinstance(payload, Mapping):
        return []
    if "overall" in payload:
        return [dict(payload)]
    if "models" in payload:
        models_val = payload["models"]
        if isinstance(models_val, list):
            return [dict(item) for item in models_val if isinstance(item, Mapping)]
        if isinstance(models_val, Mapping):
            entries: list[dict[str, Any]] = []
            for name, entry in sorted(models_val.items()):
                if isinstance(entry, Mapping):
                    rec = dict(entry)
                    rec.setdefault("model_name", str(name))
                    entries.append(rec)
            return entries
    entries = []
    for name, val in sorted(payload.items()):
        if isinstance(val, Mapping) and "overall" in val:
            rec = dict(val)
            rec.setdefault("model_name", str(name))
            entries.append(rec)
    return entries


def _build_extraction_and_agreement_section(
    reports_dir: Path,
    out_dir: Path,
) -> dict[str, Any]:
    """Objective 3: build extraction F1/cost/latency and Cohen's kappa tables."""
    extraction_dir = reports_dir / "extraction"
    agreement_path = reports_dir / "annotation" / "agreement.json"

    score_entries: list[dict[str, Any]] = []
    if extraction_dir.is_dir():
        primary = extraction_dir / "scores.json"
        candidate_files: list[Path] = []
        if primary.is_file():
            candidate_files.append(primary)
        candidate_files.extend(sorted(extraction_dir.glob("scores_*.json")))
        for sf in candidate_files:
            loaded = json.loads(sf.read_text(encoding="utf-8"))
            score_entries.extend(_normalize_extraction_score_entries(loaded))

    has_agreement = agreement_path.is_file()
    has_extraction = len(score_entries) > 0

    if not has_agreement and not has_extraction:
        return {
            "status": "pending",
            "markdown": (
                "[Pending execution] — expected `reports/annotation/agreement.json` "
                "and/or `reports/extraction/scores.json`."
            ),
            "files": [],
        }

    generated_files: list[str] = []
    md_parts: list[str] = []

    if has_agreement:
        agr = json.loads(agreement_path.read_text(encoding="utf-8"))
        a_headers = [
            "Notes Compared",
            "Tokens Compared",
            "Token Kappa (Eq 3.1)",
            "Entity Kappa",
            "Entity F1",
            "Threshold",
            "Meets Threshold",
        ]
        a_rows = [
            [
                str(agr.get("n_notes_compared", "")),
                str(agr.get("n_tokens_compared", "")),
                _fmt_float(agr.get("token_kappa"), 4),
                _fmt_float(agr.get("entity_kappa"), 4),
                _fmt_float(agr.get("entity_f1"), 4),
                _fmt_float(agr.get("threshold", 0.80), 2),
                "Yes" if agr.get("meets_threshold") else "No",
            ]
        ]
        a_csv = _write_csv(out_dir / "table_o3_annotation_agreement.csv", a_headers, a_rows)
        a_tex = out_dir / "table_o3_annotation_agreement.tex"
        a_tex.write_text(
            _render_latex_table(
                a_headers,
                a_rows,
                caption="Inter-Annotator Agreement (Cohen's Kappa, Equation 3.1)",
                label="tab:o3_annotation_agreement",
                col_spec="rrrrrrl",
            ),
            encoding="utf-8",
        )
        generated_files.extend([str(a_csv), str(a_tex)])
        md_parts.append("### Annotation Quality (Cohen's Kappa, Eq 3.1)\n")
        md_parts.append(_render_markdown_table(a_headers, a_rows))
    else:
        md_parts.append(
            "### Annotation Quality\n\n"
            "[Pending execution] — expected `reports/annotation/agreement.json`."
        )

    if has_extraction:
        ov_headers = [
            "Model",
            "Notes",
            "Precision",
            "Recall",
            "Micro F1",
            "C_1000 (USD, Eq 3.7)",
            "Median Latency (ms)",
            "P95 Latency (ms)",
        ]
        ov_rows: list[list[str]] = []
        ent_rows: list[list[str]] = []
        lang_rows: list[list[str]] = []
        src_rows: list[list[str]] = []

        for entry in score_entries:
            model_name = str(entry.get("model_name", "unknown"))
            overall = entry.get("overall", {})
            latency = entry.get("latency") or {}
            cost = entry.get("cost") or {}
            c1000_val = entry.get("c1000_usd", cost.get("c1000_usd"))

            ov_rows.append(
                [
                    model_name,
                    str(entry.get("n_notes", "")),
                    _fmt_float(overall.get("precision"), 4),
                    _fmt_float(overall.get("recall"), 4),
                    _fmt_float(overall.get("f1"), 4),
                    _fmt_float(c1000_val, 4),
                    _fmt_float(latency.get("median_ms"), 2),
                    _fmt_float(latency.get("p95_ms"), 2),
                ]
            )

            for ent_name, m in sorted((entry.get("per_entity") or {}).items()):
                ent_rows.append(
                    [
                        model_name,
                        str(ent_name),
                        _fmt_float(m.get("precision"), 4),
                        _fmt_float(m.get("recall"), 4),
                        _fmt_float(m.get("f1"), 4),
                        str(m.get("support", "")),
                    ]
                )

            for lang_name, m in sorted((entry.get("per_language") or {}).items()):
                lang_rows.append(
                    [
                        model_name,
                        str(lang_name),
                        str(m.get("n_notes", "")),
                        _fmt_float(m.get("precision"), 4),
                        _fmt_float(m.get("recall"), 4),
                        _fmt_float(m.get("f1"), 4),
                    ]
                )

            for src_name, m in sorted((entry.get("per_source") or {}).items()):
                src_rows.append(
                    [
                        model_name,
                        str(src_name),
                        str(m.get("n_notes", "")),
                        _fmt_float(m.get("precision"), 4),
                        _fmt_float(m.get("recall"), 4),
                        _fmt_float(m.get("f1"), 4),
                    ]
                )

        ov_csv = _write_csv(out_dir / "table_o3_extraction_overall.csv", ov_headers, ov_rows)
        ov_tex = out_dir / "table_o3_extraction_overall.tex"
        ov_tex.write_text(
            _render_latex_table(
                ov_headers,
                ov_rows,
                caption="Extraction Accuracy, Cost per 1,000 Notes, and Latency (Objective 3)",
                label="tab:o3_extraction_overall",
                col_spec="lrrrrrrr",
            ),
            encoding="utf-8",
        )
        generated_files.extend([str(ov_csv), str(ov_tex)])
        md_parts.append("\n### Overall Extraction Accuracy, Cost & Latency\n")
        md_parts.append(_render_markdown_table(ov_headers, ov_rows))

        if ent_rows:
            e_headers = ["Model", "Entity", "Precision", "Recall", "F1", "Support"]
            e_csv = _write_csv(out_dir / "table_o3_extraction_entity.csv", e_headers, ent_rows)
            e_tex = out_dir / "table_o3_extraction_entity.tex"
            e_tex.write_text(
                _render_latex_table(
                    e_headers,
                    ent_rows,
                    caption="Extraction Per-Entity Precision, Recall, and F1",
                    label="tab:o3_extraction_entity",
                    col_spec="llrrrr",
                ),
                encoding="utf-8",
            )
            generated_files.extend([str(e_csv), str(e_tex)])
            md_parts.append("\n### Extraction by Entity Type\n")
            md_parts.append(_render_markdown_table(e_headers, ent_rows))

        if lang_rows:
            l_headers = ["Model", "Language", "Notes", "Precision", "Recall", "F1"]
            l_csv = _write_csv(out_dir / "table_o3_extraction_language.csv", l_headers, lang_rows)
            l_tex = out_dir / "table_o3_extraction_language.tex"
            l_tex.write_text(
                _render_latex_table(
                    l_headers,
                    lang_rows,
                    caption="Extraction Performance by Language (English, Pidgin, Mixed)",
                    label="tab:o3_extraction_language",
                    col_spec="llrrrr",
                ),
                encoding="utf-8",
            )
            generated_files.extend([str(l_csv), str(l_tex)])
            md_parts.append("\n### Extraction by Language\n")
            md_parts.append(_render_markdown_table(l_headers, lang_rows))

        if src_rows:
            s_headers = ["Model", "Source", "Notes", "Precision", "Recall", "F1"]
            s_csv = _write_csv(out_dir / "table_o3_extraction_source.csv", s_headers, src_rows)
            s_tex = out_dir / "table_o3_extraction_source.tex"
            s_tex.write_text(
                _render_latex_table(
                    s_headers,
                    src_rows,
                    caption="Extraction Performance by Note Source (Synthetic vs Collected)",
                    label="tab:o3_extraction_source",
                    col_spec="llrrrr",
                ),
                encoding="utf-8",
            )
            generated_files.extend([str(s_csv), str(s_tex)])
            md_parts.append("\n### Extraction by Note Source\n")
            md_parts.append(_render_markdown_table(s_headers, src_rows))
    else:
        md_parts.append(
            "\n### Extraction Scores\n\n"
            "[Pending execution] — expected `reports/extraction/scores.json`."
        )

    return {
        "status": "available" if (has_agreement and has_extraction) else "partial",
        "markdown": "\n".join(md_parts),
        "files": generated_files,
    }


def render_stock_over_time_svg(
    rows: Sequence[Mapping[str, Any]],
    *,
    scenario: str | None = None,
    max_items: int = 3,
    width: int = 860,
    panel_height: int = 230,
) -> str:
    """Render a publication-ready pure-SVG stock-over-time comparison chart (zero matplotlib).

    Plots ``ending_stock`` vs ``day_index`` across policies for up to ``max_items``
    representative items from the selected simulation scenario.
    """
    if not rows:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="120">'
            '<text x="20" y="60" font-family="sans-serif" font-size="14">'
            "No simulation records available.</text></svg>"
        )

    scenarios = sorted({str(r.get("scenario") or "base") for r in rows})
    chosen_scenario = scenario or ("base" if "base" in scenarios else scenarios[0])
    filtered = [r for r in rows if str(r.get("scenario") or "base") == chosen_scenario]

    policies = sorted({str(r["policy"]) for r in filtered})
    items = sorted({str(r["item_nbr"]) for r in filtered})[:max_items]

    # Group series: series[item][policy] -> sorted list of (day_index, ending_stock, stockout)
    series: dict[str, dict[str, list[tuple[int, float, bool]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in filtered:
        item_key = str(r["item_nbr"])
        if item_key not in items:
            continue
        policy_key = str(r["policy"])
        day_idx = int(float(r.get("day_index", 0)))
        end_stock = float(r.get("ending_stock", 0.0))
        raw_so = str(r.get("stockout", "false")).strip().lower()
        is_so = raw_so in {"1", "true", "yes"}
        series[item_key][policy_key].append((day_idx, end_stock, is_so))

    for item_key in items:
        for policy_key in policies:
            series[item_key][policy_key].sort(key=lambda pt: pt[0])

    header_h = 56
    gap_y = 20
    footer_h = 24
    total_h = header_h + len(items) * panel_height + max(0, len(items) - 1) * gap_y + footer_h

    margin_l = 66
    margin_r = 24
    plot_w = width - margin_l - margin_r

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total_h}" '
        f'viewBox="0 0 {width} {total_h}">',
        "<style>"
        "text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; "
        "fill: #1f2937; }"
        ".title { font-size: 16px; font-weight: 700; }"
        ".subtitle { font-size: 12px; fill: #4b5563; }"
        ".axis-label { font-size: 11px; fill: #4b5563; }"
        ".panel-title { font-size: 13px; font-weight: 600; }"
        ".grid { stroke: #e5e7eb; stroke-width: 1; }"
        ".axis { stroke: #374151; stroke-width: 1.2; }"
        "</style>",
        f'<rect x="0" y="0" width="{width}" height="{total_h}" fill="#ffffff"/>',
        f'<text x="{margin_l}" y="24" class="title">'
        f"Ending Stock Over Time — Scenario: {html.escape(chosen_scenario)}</text>",
    ]

    # Legend
    legend_x = margin_l
    legend_y = 44
    for p_idx, policy in enumerate(policies):
        color = _SVG_COLORS[p_idx % len(_SVG_COLORS)]
        parts.append(
            f'<line x1="{legend_x}" y1="{legend_y - 4}" x2="{legend_x + 22}" y2="{legend_y - 4}" '
            f'stroke="{color}" stroke-width="2.5"/>'
        )
        parts.append(
            f'<text x="{legend_x + 28}" y="{legend_y}" class="subtitle">'
            f"{html.escape(policy)}</text>"
        )
        legend_x += 150

    parts.append(
        f'<circle cx="{legend_x + 6}" cy="{legend_y - 4}" r="3.5" fill="#dc2626"/>'
        f'<text x="{legend_x + 16}" y="{legend_y}" class="subtitle">Stockout day</text>'
    )

    for idx, item_key in enumerate(items):
        top = header_h + idx * (panel_height + gap_y)
        plot_top = top + 28
        plot_bottom = top + panel_height - 30
        plot_h = max(40, plot_bottom - plot_top)

        all_pts = [pt for p in policies for pt in series[item_key].get(p, [])]
        min_day = min((pt[0] for pt in all_pts), default=0)
        max_day = max((pt[0] for pt in all_pts), default=1)
        day_span = max(1, max_day - min_day)
        max_stock = max((pt[1] for pt in all_pts), default=1.0)
        y_max = max(1.0, max_stock * 1.1)

        parts.append(
            f'<rect x="{margin_l}" y="{plot_top}" width="{plot_w}" height="{plot_h}" '
            f'fill="#f9fafb" stroke="#e5e7eb" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{margin_l}" y="{top + 18}" class="panel-title">'
            f"Item {html.escape(item_key)}</text>"
        )

        # Horizontal gridlines & y-ticks (4 ticks)
        for tick_i in range(5):
            frac = tick_i / 4.0
            y_val = y_max * frac
            y_pos = plot_bottom - frac * plot_h
            parts.append(
                f'<line x1="{margin_l}" y1="{y_pos:.1f}" '
                f'x2="{margin_l + plot_w}" y2="{y_pos:.1f}" class="grid"/>'
            )
            parts.append(
                f'<text x="{margin_l - 8}" y="{y_pos + 4:.1f}" '
                f'text-anchor="end" class="axis-label">{y_val:.0f}</text>'
            )

        # Axes
        parts.append(
            f'<line x1="{margin_l}" y1="{plot_top}" x2="{margin_l}" '
            f'y2="{plot_bottom}" class="axis"/>'
        )
        parts.append(
            f'<line x1="{margin_l}" y1="{plot_bottom}" x2="{margin_l + plot_w}" '
            f'y2="{plot_bottom}" class="axis"/>'
        )

        # X ticks (start, mid, end)
        for x_day in sorted({min_day, (min_day + max_day) // 2, max_day}):
            x_pos = margin_l + ((x_day - min_day) / day_span) * plot_w
            parts.append(
                f'<text x="{x_pos:.1f}" y="{plot_bottom + 16}" '
                f'text-anchor="middle" class="axis-label">Day {x_day}</text>'
            )

        # Policy polylines and stockout dots
        for p_idx, policy in enumerate(policies):
            pts = series[item_key].get(policy, [])
            if not pts:
                continue
            color = _SVG_COLORS[p_idx % len(_SVG_COLORS)]
            coords: list[str] = []
            for day_idx, stock_val, _is_so in pts:
                x = margin_l + ((day_idx - min_day) / day_span) * plot_w
                y = plot_bottom - (stock_val / y_max) * plot_h
                coords.append(f"{x:.1f},{y:.1f}")
            parts.append(
                f'<polyline fill="none" stroke="{color}" stroke-width="2" '
                f'points="{" ".join(coords)}"/>'
            )
            for day_idx, stock_val, is_so in pts:
                if is_so:
                    x = margin_l + ((day_idx - min_day) / day_span) * plot_w
                    y = plot_bottom - (stock_val / y_max) * plot_h
                    parts.append(
                        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" '
                        f'fill="#dc2626" stroke="#ffffff" stroke-width="0.8"/>'
                    )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _build_simulation_section(reports_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Objective 4: build simulation summary table (Eq 3.8, 3.9) and pure-SVG chart."""
    log_path = reports_dir / "simulation" / "log.csv"
    if not log_path.is_file():
        return {
            "status": "pending",
            "markdown": (
                "[Pending execution] — expected `reports/simulation/log.csv` "
                "(Objective 4 restock policy simulation log)."
            ),
            "files": [],
        }

    rows = _read_csv_dicts(log_path)
    if not rows:
        return {
            "status": "pending",
            "markdown": "[Pending execution] — `reports/simulation/log.csv` is empty.",
            "files": [],
        }

    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        scenario = r.get("scenario") or "base"
        policy = r.get("policy") or "unknown"
        grouped[(scenario, policy)].append(r)

    headers = [
        "Scenario",
        "Policy",
        "Items",
        "Fill Rate (Eq 3.8)",
        "Stockout Rate (Eq 3.9)",
        "Avg End-of-Day Stock",
        "Orders / Item",
        "Total Orders",
    ]
    table_rows: list[list[str]] = []

    for scenario, policy in sorted(grouped.keys()):
        sub = grouped[(scenario, policy)]
        total_demand = sum(float(r.get("demand", 0.0) or 0.0) for r in sub)
        total_met = sum(float(r.get("met_demand", 0.0) or 0.0) for r in sub)
        stockout_days = sum(
            1 for r in sub if str(r.get("stockout", "")).strip().lower() in {"1", "true", "yes"}
        )
        n_item_days = len(sub)
        ending_stocks = [float(r.get("ending_stock", 0.0) or 0.0) for r in sub]
        total_orders = sum(1 for r in sub if float(r.get("order_placed", 0.0) or 0.0) > 0.0)
        n_items = len({str(r.get("item_nbr", "")) for r in sub})

        fill_rate = (total_met / total_demand) if total_demand > 1e-12 else 1.0
        stockout_rate = (stockout_days / n_item_days) if n_item_days > 0 else 0.0
        avg_stock = float(np.mean(ending_stocks)) if ending_stocks else 0.0
        orders_per_item = (total_orders / n_items) if n_items > 0 else 0.0

        table_rows.append(
            [
                scenario,
                policy,
                str(n_items),
                _fmt_pct(fill_rate * 100.0, 2),
                _fmt_pct(stockout_rate * 100.0, 2),
                _fmt_float(avg_stock, 2),
                _fmt_float(orders_per_item, 2),
                str(total_orders),
            ]
        )

    out_csv = _write_csv(out_dir / "table_o4_simulation.csv", headers, table_rows)
    out_tex = out_dir / "table_o4_simulation.tex"
    out_tex.write_text(
        _render_latex_table(
            headers,
            table_rows,
            caption="Restock Policy Simulation Results (Equations 3.8 & 3.9, Objective 4)",
            label="tab:o4_simulation",
            col_spec="llrrrrrr",
        ),
        encoding="utf-8",
    )

    svg_content = render_stock_over_time_svg(rows)
    out_svg = out_dir / "figure_o4_stock_over_time.svg"
    out_svg.write_text(svg_content, encoding="utf-8")

    md_table = _render_markdown_table(headers, table_rows)
    md_full = (
        f"{md_table}\n\n"
        f"![Ending stock over time](figure_o4_stock_over_time.svg)"
    )

    return {
        "status": "available",
        "markdown": md_full,
        "svg_path": str(out_svg),
        "files": [str(out_csv), str(out_tex), str(out_svg)],
    }


def _build_usability_section(reports_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Objective 5: run ``pipelines.usability.sus`` on ``usability/participants.csv``."""
    csv_path = reports_dir / "usability" / "participants.csv"
    if not csv_path.is_file():
        return {
            "status": "pending",
            "markdown": (
                "[Pending execution] — expected `reports/usability/participants.csv` "
                "(Objective 5 / TC14 usability study scores, participant codes only)."
            ),
            "files": [],
        }

    result = analyze_usability_csv(csv_path)
    sus = result["sus"]
    participants = result["participants"]
    tasks = result["tasks"]

    json_out = out_dir / "usability_summary.json"
    json_out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    p_headers = ["Participant Code", "SUS Score (Eq 3.10)"]
    p_rows = [[p["participant_code"], _fmt_float(p["sus_score"], 2)] for p in participants]
    p_csv = _write_csv(out_dir / "table_o5_sus_participants.csv", p_headers, p_rows)

    ci_str = (
        f"[{sus['ci_95_lower']:.2f}, {sus['ci_95_upper']:.2f}]"
        if sus["ci_95_lower"] is not None and sus["ci_95_upper"] is not None
        else "N/A (n < 2)"
    )
    s_headers = ["n", "Mean SUS", "SD", "95% t-CI", "Min", "Max", "Meets O5 (>= 68)"]
    s_rows = [
        [
            str(sus["n"]),
            _fmt_float(sus["mean"], 2),
            _fmt_float(sus["std"], 2),
            ci_str,
            _fmt_float(sus["min"], 2),
            _fmt_float(sus["max"], 2),
            "Yes" if sus["meets_objective_5"] else "No",
        ]
    ]
    s_csv = _write_csv(out_dir / "table_o5_sus_summary.csv", s_headers, s_rows)

    t_headers = [
        "Task",
        "Attempted",
        "Completed",
        "Completion Rate",
        "Mean Time (s)",
        "Median Time (s)",
    ]
    t_rows = [
        [
            t["task_name"],
            str(t["n_attempted"]),
            str(t["n_completed"]),
            _fmt_pct(t["completion_rate_pct"], 1),
            _fmt_float(t["mean_time_s"], 1),
            _fmt_float(t["median_time_s"], 1),
        ]
        for t in tasks
    ]
    t_csv = _write_csv(out_dir / "table_o5_sus_tasks.csv", t_headers, t_rows)

    sus_tex = out_dir / "table_o5_sus.tex"
    sus_tex.write_text(
        _render_latex_table(
            s_headers,
            s_rows,
            caption="System Usability Scale (SUS) Summary with 95% Student's t CI (Objective 5)",
            label="tab:o5_sus_summary",
            col_spec="rrrrrrl",
        )
        + "\n"
        + _render_latex_table(
            t_headers,
            t_rows,
            caption="Usability Study Task Completion Rates and Completion Times",
            label="tab:o5_task_completion",
            col_spec="lrrrrr",
        ),
        encoding="utf-8",
    )

    md_full = (
        "### SUS Summary (Equation 3.10)\n\n"
        + _render_markdown_table(s_headers, s_rows)
        + "\n\n### Per-Participant SUS Scores\n\n"
        + _render_markdown_table(p_headers, p_rows)
        + "\n\n### Task Completion & Timing\n\n"
        + _render_markdown_table(t_headers, t_rows)
    )

    return {
        "status": "available",
        "sus": sus,
        "markdown": md_full,
        "files": [str(json_out), str(p_csv), str(s_csv), str(t_csv), str(sus_tex)],
    }


def build_report(reports_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Build all available Chapter 4 Markdown, CSV, LaTeX, and SVG artefacts.

    Any missing experiment input is cleanly flagged as ``[Pending execution]``
    in ``chapter4_summary.md`` so partial runs always succeed without crashing.
    """
    resolved_reports = reports_dir.expanduser().resolve()
    resolved_out = out_dir.expanduser().resolve()
    resolved_out.mkdir(parents=True, exist_ok=True)

    sec_functional = _build_functional_section(resolved_reports, resolved_out)
    sec_forecast = _build_forecast_section(resolved_reports, resolved_out)
    sec_extraction = _build_extraction_and_agreement_section(resolved_reports, resolved_out)
    sec_simulation = _build_simulation_section(resolved_reports, resolved_out)
    sec_usability = _build_usability_section(resolved_reports, resolved_out)

    summary_lines = [
        "# Chapter 4 — Implementation and Evaluation Summary",
        "",
        "*Auto-generated by `python -m pipelines.report` from saved experiment artefacts "
        "(thesis Section 3.7.5). Never edit numbers by hand.*",
        "",
        "## 4.4 Forecasting Results (Objective 2)",
        "",
        sec_forecast["markdown"],
        "",
        "## 4.5 Multilingual Extraction & Annotation Agreement (Objective 3)",
        "",
        sec_extraction["markdown"],
        "",
        "## 4.6 Restock Policy Simulation (Objective 4)",
        "",
        sec_simulation["markdown"],
        "",
        "## 4.7 Functional Testing — Thesis Table 3.11 (Objective 1)",
        "",
        sec_functional["markdown"],
        "",
        "## 4.8 Usability Study — SUS & Task Completion (Objective 5 / TC14)",
        "",
        sec_usability["markdown"],
        "",
    ]

    summary_path = resolved_out / "chapter4_summary.md"
    summary_path.write_text("\n".join(summary_lines), encoding="utf-8")

    manifest: dict[str, Any] = {
        "reports_dir": str(resolved_reports),
        "out_dir": str(resolved_out),
        "summary_path": str(summary_path),
        "sections": {
            "functional": {"status": sec_functional["status"], "files": sec_functional["files"]},
            "forecast": {"status": sec_forecast["status"], "files": sec_forecast["files"]},
            "extraction": {"status": sec_extraction["status"], "files": sec_extraction["files"]},
            "simulation": {"status": sec_simulation["status"], "files": sec_simulation["files"]},
            "usability": {"status": sec_usability["status"], "files": sec_usability["files"]},
        },
    }
    manifest_path = resolved_out / "report_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    manifest["manifest_path"] = str(manifest_path)
    return manifest


__all__ = ["build_report", "render_stock_over_time_svg"]
