"""System Usability Scale (SUS) scorer and task-completion analyser (E13-S3, O5, TC14).

Implements thesis Section 3.7.4, Section 3.9, and Equation 3.10:
- Computes individual participant SUS scores via **Equation 3.10**:
  ``SUS_i = 2.5 * (sum_{odd k}(x_{ik} - 1) + sum_{even k}(5 - x_{ik}))``
  for ``k = 1..10`` (1-indexed Likert responses in ``{1, 2, 3, 4, 5}``).
- Computes sample size ``n``, ``mean``, sample standard deviation ``std``
  (``ddof=1``), 95% confidence interval ``mean ± t_{0.975, n-1} * std / sqrt(n)``
  (using exact Student's t critical values for ``df = 1..30`` with SciPy /
  Cornish-Fisher fallback for ``df > 30``), ``min``, ``max``, and the Objective 5
  pass flag ``meets_objective_5`` (``mean >= 68.0``).
- Computes per-task completion rates and completion-time summary statistics
  (mean, median, min, max) across the four thesis tasks.
- Enforces a strict privacy guard (NDPA 2023 / thesis Section 3.9): refuses any
  CSV containing PII column headers (``name``, ``phone``, ``email``, ``address``).

CLI:
    python -m pipelines.usability.sus --input <participants.csv> --out <json>
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

SUS_TARGET_SCORE = 68.0
SUS_NUM_ITEMS = 10

# Exact two-sided 95% Student's t critical values t_{0.975, df} for df = 1..30.
T_CRITICAL_975: dict[int, float] = {
    1: 12.706205,
    2: 4.302653,
    3: 3.182446,
    4: 2.776445,
    5: 2.570582,
    6: 2.446912,
    7: 2.364624,
    8: 2.306004,
    9: 2.262157,
    10: 2.228139,
    11: 2.200985,
    12: 2.178813,
    13: 2.160369,
    14: 2.144787,
    15: 2.131450,
    16: 2.119905,
    17: 2.109816,
    18: 2.100922,
    19: 2.093024,
    20: 2.085963,
    21: 2.079614,
    22: 2.073873,
    23: 2.068658,
    24: 2.063899,
    25: 2.059539,
    26: 2.055529,
    27: 2.051831,
    28: 2.048407,
    29: 2.045230,
    30: 2.042272,
}

# Normal 97.5% quantile used for df > 30 Cornish-Fisher fallback when SciPy is absent.
_Z_975 = 1.959963984540054

# Forbidden PII column header tokens (thesis Section 3.9, NDPA 2023).
FORBIDDEN_PII_TOKENS: frozenset[str] = frozenset(
    {
        "name",
        "phone",
        "mobile",
        "telephone",
        "tel",
        "email",
        "address",
    }
)

# Canonical 4 thesis usability tasks (thesis Section 3.7.4, E13-S1).
THESIS_TASKS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "task1",
        "Add a product",
        ("task1_completed", "t1_completed", "task_1_completed", "task1_done", "t1_done"),
        ("task1_time_s", "t1_time_s", "task_1_time_s", "task1_seconds", "t1_seconds"),
    ),
    (
        "task2",
        "Record a sale in own words (English or Pidgin)",
        ("task2_completed", "t2_completed", "task_2_completed", "task2_done", "t2_done"),
        ("task2_time_s", "t2_time_s", "task_2_time_s", "task2_seconds", "t2_seconds"),
    ),
    (
        "task3",
        "Record a purchase",
        ("task3_completed", "t3_completed", "task_3_completed", "task3_done", "t3_done"),
        ("task3_time_s", "t3_time_s", "task_3_time_s", "task3_seconds", "t3_seconds"),
    ),
    (
        "task4",
        "Find restock recommendation",
        ("task4_completed", "t4_completed", "task_4_completed", "task4_done", "t4_done"),
        ("task4_time_s", "t4_time_s", "task_4_time_s", "task4_seconds", "t4_seconds"),
    ),
)

_TRUE_STRINGS: frozenset[str] = frozenset(
    {"1", "true", "t", "yes", "y", "pass", "passed", "completed", "complete", "done"}
)
_FALSE_STRINGS: frozenset[str] = frozenset(
    {"0", "false", "f", "no", "n", "fail", "failed", "incomplete", "skipped"}
)


class PrivacyViolationError(ValueError):
    """Raised when usability CSV data contains prohibited PII column headers (thesis 3.9)."""


def check_no_pii_headers(headers: Sequence[str]) -> None:
    """Enforce thesis Section 3.9 privacy guard: reject CSVs with PII column headers.

    Rejects headers matching or containing forbidden PII tokens such as ``name``,
    ``phone``, ``email``, or ``address`` (case-insensitive).
    """
    violations: list[str] = []
    for raw_header in headers:
        cleaned = raw_header.strip().lower()
        if not cleaned:
            continue
        tokens = set(re.split(r"[^a-z0-9]+", cleaned))
        if cleaned in FORBIDDEN_PII_TOKENS or bool(tokens & FORBIDDEN_PII_TOKENS):
            violations.append(raw_header.strip())

    if violations:
        joined = ", ".join(sorted(violations))
        msg = (
            f"Privacy violation (thesis Section 3.9 / NDPA 2023): usability CSV contains "
            f"prohibited PII column header(s): {joined}. Remove personal identifiers and "
            f"use anonymous participant codes (e.g., P01..P10) only."
        )
        raise PrivacyViolationError(msg)


def student_t_critical_95(df: int) -> float:
    """Return two-sided 95% Student's t critical value ``t_{0.975, df}``.

    Uses exact precomputed values for ``df = 1..30``, falls back to
    ``scipy.stats.t.ppf(0.975, df)`` when SciPy is installed, and otherwise uses
    the Cornish-Fisher expansion (accurate to < 1e-6 for ``df > 30``).
    """
    if df < 1:
        msg = f"Degrees of freedom df must be >= 1, got {df}."
        raise ValueError(msg)
    if df in T_CRITICAL_975:
        return T_CRITICAL_975[df]

    try:
        scipy_stats = importlib.import_module("scipy.stats")
        return float(scipy_stats.t.ppf(0.975, df))
    except ImportError:
        z = _Z_975
        z3 = z * z * z
        z5 = z3 * z * z
        term1 = (z3 + z) / (4.0 * df)
        term2 = (5.0 * z5 + 16.0 * z3 + 3.0 * z) / (96.0 * df * df)
        return float(z + term1 + term2)


def compute_sus_score(responses: Sequence[int | float]) -> float:
    """Compute a single participant's SUS score using thesis Equation 3.10.

    Equation 3.10::

        SUS_i = 2.5 * (sum_{odd k}(x_{ik} - 1) + sum_{even k}(5 - x_{ik}))

    for 1-indexed items ``k = 1..10`` with integer Likert responses in ``1..5``.
    """
    if len(responses) != SUS_NUM_ITEMS:
        msg = f"SUS requires exactly {SUS_NUM_ITEMS} item responses, got {len(responses)}."
        raise ValueError(msg)

    odd_sum = 0.0
    even_sum = 0.0
    for idx, raw_val in enumerate(responses, start=1):
        if isinstance(raw_val, bool):
            msg = f"SUS item {idx} must be an integer in 1..5, got bool {raw_val!r}."
            raise ValueError(msg)
        val = float(raw_val)
        if not math.isfinite(val) or val < 1.0 or val > 5.0 or not val.is_integer():
            msg = f"SUS item {idx} must be an integer in 1..5, got {raw_val!r}."
            raise ValueError(msg)
        if idx % 2 == 1:
            odd_sum += val - 1.0
        else:
            even_sum += 5.0 - val

    return float(2.5 * (odd_sum + even_sum))


def summarize_sus_scores(
    scores: Sequence[float],
    *,
    target: float = SUS_TARGET_SCORE,
) -> dict[str, Any]:
    """Summarize participant SUS scores with sample SD and 95% Student's t CI.

    Implements thesis Section 3.7.4 / Objective 5 (``mean ± t_{0.975, n-1} * std / sqrt(n)``):
    - ``std`` uses sample standard deviation (``ddof=1``) when ``n >= 2``.
    - ``meets_objective_5`` is ``True`` iff ``mean >= target`` (default ``68.0``).
    """
    if not scores:
        msg = "Cannot summarize empty SUS score sequence."
        raise ValueError(msg)

    arr = np.asarray([float(s) for s in scores], dtype=np.float64)
    if not np.all(np.isfinite(arr)):
        msg = "SUS scores must be finite numbers."
        raise ValueError(msg)

    n = int(arr.shape[0])
    mean_val = float(np.mean(arr))
    median_val = float(np.median(arr))
    min_val = float(np.min(arr))
    max_val = float(np.max(arr))

    t_crit: float | None
    half_width: float | None
    ci_lower: float | None
    ci_upper: float | None

    if n >= 2:
        std_val = float(np.std(arr, ddof=1))
        se_val = float(std_val / math.sqrt(n))
        df = n - 1
        t_val = student_t_critical_95(df)
        hw_val = float(t_val * se_val)
        t_crit = t_val
        half_width = hw_val
        ci_lower = float(mean_val - hw_val)
        ci_upper = float(mean_val + hw_val)
    else:
        std_val = 0.0
        se_val = 0.0
        df = 0
        t_crit = None
        half_width = None
        ci_lower = None
        ci_upper = None

    return {
        "n": n,
        "mean": mean_val,
        "median": median_val,
        "std": std_val,
        "se": se_val,
        "df": df,
        "t_critical_95": t_crit,
        "ci_95_half_width": half_width,
        "ci_95_lower": ci_lower,
        "ci_95_upper": ci_upper,
        "min": min_val,
        "max": max_val,
        "target": float(target),
        "meets_objective_5": bool(mean_val >= float(target)),
    }


def _lookup_ci_key(row: Mapping[str, Any], candidates: Sequence[str]) -> Any:
    lowered = {k.strip().lower(): v for k, v in row.items() if k is not None}
    for cand in candidates:
        if cand in lowered:
            return lowered[cand]
    return None


def _parse_bool(raw: Any) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text == "":
        return None
    if text in _TRUE_STRINGS:
        return True
    if text in _FALSE_STRINGS:
        return False
    msg = f"Cannot parse boolean completion flag from {raw!r}."
    raise ValueError(msg)


def _parse_optional_float(raw: Any) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if text == "":
        return None
    val = float(text)
    if not math.isfinite(val) or val < 0.0:
        msg = f"Task completion time must be a finite non-negative number, got {raw!r}."
        raise ValueError(msg)
    return val


def _extract_sus_responses(row: Mapping[str, Any], participant_code: str) -> list[int]:
    responses: list[int] = []
    for k in range(1, SUS_NUM_ITEMS + 1):
        candidates = (
            f"q{k}",
            f"q_{k}",
            f"sus{k}",
            f"sus_{k}",
            f"sus_q{k}",
            f"item{k}",
            f"item_{k}",
        )
        raw = _lookup_ci_key(row, candidates)
        if raw is None or str(raw).strip() == "":
            msg = (
                f"Participant '{participant_code}' is missing SUS item {k} "
                f"(expected column e.g. 'q{k}' or 'sus_{k}')."
            )
            raise ValueError(msg)
        val = float(str(raw).strip())
        if not math.isfinite(val) or val < 1.0 or val > 5.0 or not val.is_integer():
            msg = f"Participant '{participant_code}' SUS item {k} must be 1..5, got {raw!r}."
            raise ValueError(msg)
        responses.append(int(val))
    return responses


def analyze_usability_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    headers: Sequence[str] | None = None,
    target: float = SUS_TARGET_SCORE,
) -> dict[str, Any]:
    """Score participant SUS responses and compute per-task completion & timing tables."""
    if headers is not None:
        check_no_pii_headers(headers)
    elif rows:
        all_keys: list[str] = []
        for row in rows:
            all_keys.extend(str(k) for k in row)
        check_no_pii_headers(all_keys)

    if not rows:
        msg = "Usability dataset contains no participant rows."
        raise ValueError(msg)

    participants: list[dict[str, Any]] = []
    sus_scores: list[float] = []

    task_completions: dict[str, list[bool]] = {t[0]: [] for t in THESIS_TASKS}
    task_times: dict[str, list[float]] = {t[0]: [] for t in THESIS_TASKS}

    for idx, row in enumerate(rows, start=1):
        raw_code = _lookup_ci_key(
            row, ("participant_code", "participant_id", "code", "participant")
        )
        code = str(raw_code).strip() if raw_code is not None else ""
        if not code:
            code = f"P{idx:02d}"

        responses = _extract_sus_responses(row, code)
        score = compute_sus_score(responses)
        sus_scores.append(score)

        task_record: dict[str, dict[str, Any]] = {}
        for task_id, _task_name, comp_cols, time_cols in THESIS_TASKS:
            comp = _parse_bool(_lookup_ci_key(row, comp_cols))
            time_s = _parse_optional_float(_lookup_ci_key(row, time_cols))
            if comp is not None:
                task_completions[task_id].append(comp)
            if time_s is not None:
                task_times[task_id].append(time_s)
            task_record[task_id] = {"completed": comp, "time_s": time_s}

        participants.append(
            {
                "participant_code": code,
                "sus_score": score,
                "responses": responses,
                "tasks": task_record,
            }
        )

    sus_summary = summarize_sus_scores(sus_scores, target=target)

    task_table: list[dict[str, Any]] = []
    for task_id, task_name, _comp_cols, _time_cols in THESIS_TASKS:
        comps = task_completions[task_id]
        times = task_times[task_id]
        n_attempted = len(comps)
        n_completed = sum(1 for c in comps if c)
        completion_rate = float(n_completed / n_attempted) if n_attempted > 0 else None

        if times:
            t_arr = np.asarray(times, dtype=np.float64)
            mean_time: float | None = float(np.mean(t_arr))
            median_time: float | None = float(np.median(t_arr))
            min_time: float | None = float(np.min(t_arr))
            max_time: float | None = float(np.max(t_arr))
        else:
            mean_time = None
            median_time = None
            min_time = None
            max_time = None

        task_table.append(
            {
                "task_id": task_id,
                "task_name": task_name,
                "n_attempted": n_attempted,
                "n_completed": n_completed,
                "completion_rate": completion_rate,
                "completion_rate_pct": (
                    float(completion_rate * 100.0) if completion_rate is not None else None
                ),
                "n_timed": len(times),
                "mean_time_s": mean_time,
                "median_time_s": median_time,
                "min_time_s": min_time,
                "max_time_s": max_time,
            }
        )

    return {
        "sus": sus_summary,
        "tasks": task_table,
        "participants": participants,
    }


def analyze_usability_csv(
    csv_path: Path,
    *,
    target: float = SUS_TARGET_SCORE,
) -> dict[str, Any]:
    """Load and analyse a usability study CSV file with privacy header validation."""
    resolved = csv_path.expanduser().resolve()
    with resolved.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            msg = f"Usability CSV '{resolved}' has no header row."
            raise ValueError(msg)
        headers = list(reader.fieldnames)
        check_no_pii_headers(headers)
        rows = [dict(row) for row in reader if any(str(v or "").strip() for v in row.values())]

    return analyze_usability_rows(rows, headers=headers, target=target)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compute Equation 3.10 SUS scores, 95% Student's t CI, and per-task "
            "completion/timing statistics from participant CSV (E13-S3, O5, TC14)."
        )
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to usability participants CSV (anonymous participant codes only).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output JSON file path.",
    )
    parser.add_argument(
        "--target",
        type=float,
        default=SUS_TARGET_SCORE,
        help=f"Objective 5 mean SUS threshold (default: {SUS_TARGET_SCORE}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.usability.sus``."""
    args = _build_parser().parse_args(argv)
    report = analyze_usability_csv(args.input, target=args.target)

    if args.out is not None:
        out_path = args.out.expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    sus = report["sus"]
    ci_str = (
        f"[{sus['ci_95_lower']:.2f}, {sus['ci_95_upper']:.2f}]"
        if sus["ci_95_lower"] is not None and sus["ci_95_upper"] is not None
        else "N/A (n < 2)"
    )
    print(
        f"SUS (n={sus['n']}): mean={sus['mean']:.2f}, sd={sus['std']:.2f}, "
        f"95% CI={ci_str}, min={sus['min']:.2f}, max={sus['max']:.2f}, "
        f"meets_O5(>={sus['target']:.1f})={sus['meets_objective_5']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
