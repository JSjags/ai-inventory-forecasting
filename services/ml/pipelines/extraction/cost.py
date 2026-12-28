"""Cost per 1,000 notes (Equation 3.7) and latency statistics for extraction models.

Implements E07-S2 and E07-S3 (thesis Section 3.7.2, Equation 3.7,
``docs/MULTILINGUAL.md`` §4, ``docs/TESTING_AND_EVALUATION.md`` §3-§4):
- ``compute_c1000`` computes LLM API cost per 1,000 notes at published paid-tier
  prices even when the experiment ran on the free tier.
- ``compute_server_cost_per_1000`` estimates self-hosted AfroXLMR compute cost
  per 1,000 notes from per-note latency and server hourly cost.
- ``compute_latency_stats`` computes median, p95, mean, min, and max latency
  in milliseconds and checks the NFR2 2-second target.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

# Reference published paid-tier Gemini 2.0 Flash prices (USD per 1M tokens).
# Override via CLI args / env whenever Google updates published rates.
DEFAULT_GEMINI_FLASH_INPUT_USD_PER_1M = 0.10
DEFAULT_GEMINI_FLASH_OUTPUT_USD_PER_1M = 0.40

NFR2_LATENCY_TARGET_MS = 2000.0
HOURS_PER_MONTH = 730.0


def _validate_non_negative(name: str, value: float) -> float:
    val = float(value)
    if not math.isfinite(val) or val < 0.0:
        msg = f"{name} must be a finite non-negative number, got {value!r}."
        raise ValueError(msg)
    return val


def compute_c1000(
    avg_input_tokens: float,
    avg_output_tokens: float,
    price_per_1m_input: float,
    price_per_1m_output: float,
) -> float:
    """Compute LLM extraction cost per 1,000 notes in USD (thesis Equation 3.7).

    Equation 3.7::

        C_1000 = 1000 * ( (avg_input_tokens / 1e6) * price_per_1m_input
                        + (avg_output_tokens / 1e6) * price_per_1m_output )

    Evaluated at the provider's published paid-tier rates even when the
    experiment executes on the free tier (thesis Section 3.7.2).
    """
    t_in = _validate_non_negative("avg_input_tokens", avg_input_tokens)
    t_out = _validate_non_negative("avg_output_tokens", avg_output_tokens)
    p_in = _validate_non_negative("price_per_1m_input", price_per_1m_input)
    p_out = _validate_non_negative("price_per_1m_output", price_per_1m_output)

    cost_per_note = (t_in / 1_000_000.0) * p_in + (t_out / 1_000_000.0) * p_out
    return float(1000.0 * cost_per_note)


def compute_c1000_from_records(
    records: Sequence[Mapping[str, Any]],
    *,
    price_per_1m_input: float = DEFAULT_GEMINI_FLASH_INPUT_USD_PER_1M,
    price_per_1m_output: float = DEFAULT_GEMINI_FLASH_OUTPUT_USD_PER_1M,
) -> dict[str, float | int]:
    """Aggregate logged per-note token counts and compute Equation 3.7 ``C_1000``."""
    if not records:
        msg = "Cannot compute C1000 from an empty sequence of prediction records."
        raise ValueError(msg)

    in_tokens = [_validate_non_negative("tokens_in", float(r["tokens_in"])) for r in records]
    out_tokens = [_validate_non_negative("tokens_out", float(r["tokens_out"])) for r in records]
    avg_in = float(sum(in_tokens) / len(in_tokens))
    avg_out = float(sum(out_tokens) / len(out_tokens))
    c1000 = compute_c1000(avg_in, avg_out, price_per_1m_input, price_per_1m_output)
    return {
        "n_notes": len(records),
        "total_input_tokens": int(sum(in_tokens)),
        "total_output_tokens": int(sum(out_tokens)),
        "avg_input_tokens": avg_in,
        "avg_output_tokens": avg_out,
        "price_per_1m_input_usd": float(price_per_1m_input),
        "price_per_1m_output_usd": float(price_per_1m_output),
        "c1000_usd": c1000,
    }


def hourly_cost_from_monthly(
    monthly_server_cost_usd: float,
    *,
    hours_per_month: float = HOURS_PER_MONTH,
) -> float:
    """Convert a monthly server bill (USD) to an hourly server rate (USD/hour)."""
    monthly = _validate_non_negative("monthly_server_cost_usd", monthly_server_cost_usd)
    hours = float(hours_per_month)
    if not math.isfinite(hours) or hours <= 0.0:
        msg = f"hours_per_month must be finite and positive, got {hours_per_month!r}."
        raise ValueError(msg)
    return float(monthly / hours)


def compute_server_cost_per_1000(
    avg_latency_ms: float,
    hourly_server_cost_usd: float,
) -> float:
    """Estimate AfroXLMR self-hosted server cost per 1,000 notes in USD (thesis 3.7.2).

    Formula::

        server_hours_for_1000_notes = (1000 * avg_latency_ms / 1000.0) / 3600.0
                                    = avg_latency_ms / 3600.0
        cost_1000_usd = server_hours_for_1000_notes * hourly_server_cost_usd
    """
    latency = _validate_non_negative("avg_latency_ms", avg_latency_ms)
    hourly = _validate_non_negative("hourly_server_cost_usd", hourly_server_cost_usd)
    hours_for_1000 = latency / 3600.0
    return float(hours_for_1000 * hourly)


def compute_latency_stats(latencies_ms: Sequence[float]) -> dict[str, float | int | bool]:
    """Compute median, p95, mean, min, and max latency in ms (thesis 3.7.2, NFR2)."""
    if not latencies_ms:
        msg = "Cannot compute latency statistics on an empty sequence."
        raise ValueError(msg)

    cleaned = [_validate_non_negative("latency_ms", float(val)) for val in latencies_ms]
    arr = np.asarray(cleaned, dtype=np.float64)
    median_ms = float(np.percentile(arr, 50))
    p95_ms = float(np.percentile(arr, 95))
    mean_ms = float(np.mean(arr))
    min_ms = float(np.min(arr))
    max_ms = float(np.max(arr))
    return {
        "count": len(cleaned),
        "median_ms": median_ms,
        "p95_ms": p95_ms,
        "mean_ms": mean_ms,
        "min_ms": min_ms,
        "max_ms": max_ms,
        "meets_nfr2_median": median_ms < NFR2_LATENCY_TARGET_MS,
        "meets_nfr2_p95": p95_ms < NFR2_LATENCY_TARGET_MS,
    }
