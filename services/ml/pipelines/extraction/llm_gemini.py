"""Experiment-only prompted Gemini Flash extraction baseline (E07-S2, NFR5 / E12-S4).

Implements thesis Section 3.6.2 and Section 3.7.2 (Objective 3):
- **Hard NFR5 / E12-S4 environment guard**: ``guard_experiment_env()`` refuses to
  run unless ``APP_ENV == "experiment"`` AND ``LLM_COMPARISON_ENABLED == "true"``.
  Never imported by ``services/ml/app/``.
- Structured JSON prompt containing the five thesis Table 3.10 entity definitions
  (``ITEM``, ``QTY``, ``UNIT``, ``PRICE``, ``AMOUNT``) and five worked training
  examples spanning English, Nigerian Pidgin, and Mixed notes.
- Deterministic decoding (``temperature=0.0``), logging ``model_version``,
  ``run_date``, ``tokens_in``, ``tokens_out``, and per-note ``latency_ms``.
- Maps returned entity spans back to original character offsets and BIO tags so
  scoring is 100% identical to AfroXLMR (``bio.py`` + ``score.py``).
- Includes a separately reported local Ollama fallback (``OllamaFallbackExtractor``)
  per thesis Section 3.2.4 / ``docs/ML_PLAN.md`` §8 (never mixed with Gemini metrics).

``google.genai`` and ``ollama`` are imported lazily so base serving and tests run
offline without the ``llm`` optional dependency group installed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipelines.extraction.bio import (
    ALLOWED_LANGUAGES,
    ENTITY_TYPES,
    locate_text_spans,
    spans_to_bio_tags,
    tokenize_with_offsets,
)
from pipelines.extraction.cost import (
    DEFAULT_GEMINI_FLASH_INPUT_USD_PER_1M,
    DEFAULT_GEMINI_FLASH_OUTPUT_USD_PER_1M,
    compute_c1000_from_records,
    compute_latency_stats,
)

DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_OLLAMA_MODEL = "llama3.2:3b"

# Privacy guard (thesis Section 3.9, docs/MULTILINGUAL.md §6):
# only synthetic notes and consented/anonymised collected notes may leave the host.
ALLOWED_PRIVACY_SOURCES: frozenset[str] = frozenset(
    {"synthetic", "collected", "collected_consented"}
)

ENTITY_DEFINITIONS: dict[str, str] = {
    "ITEM": (
        "Product name including brand and size when part of the name "
        "(e.g. 'Peak milk', 'Peak milk 400g', 'Indomie', 'gen fuel')."
    ),
    "QTY": (
        "Quantity bought or sold, including number words and fractions (e.g. '4', 'two', 'half')."
    ),
    "UNIT": (
        "Pack size or unit of measure (e.g. 'pack', 'carton', 'bag', 'crate', 'sachet', 'tin')."
    ),
    "PRICE": (
        "Price of one unit, including currency symbol or 'naira' if attached; "
        "do NOT include 'each' or 'per' (e.g. '2,500' in '2,500 each')."
    ),
    "AMOUNT": (
        "Total money paid or received, including currency symbol or 'naira' if attached "
        "(e.g. '15k', '₦10,000', '5,000 naira')."
    ),
}

# Five worked training examples spanning English, Nigerian Pidgin, and Mixed notes
# (thesis Section 3.6.2, docs/MULTILINGUAL.md §1 & §3).
FEW_SHOT_EXAMPLES: tuple[dict[str, Any], ...] = (
    {
        "language": "pcm",
        "note": "I don sell 4 pack Peak milk, 2,500 each",
        "spans": [
            {"type": "QTY", "text": "4"},
            {"type": "UNIT", "text": "pack"},
            {"type": "ITEM", "text": "Peak milk"},
            {"type": "PRICE", "text": "2,500"},
        ],
    },
    {
        "language": "en",
        "note": "Sold 3 cartons of Indomie at 15k",
        "spans": [
            {"type": "QTY", "text": "3"},
            {"type": "UNIT", "text": "cartons"},
            {"type": "ITEM", "text": "Indomie"},
            {"type": "AMOUNT", "text": "15k"},
        ],
    },
    {
        "language": "mixed",
        "note": "Supplier don bring 2 bags of Golden Penny garri at ₦18,000 per bag",
        "spans": [
            {"type": "QTY", "text": "2"},
            {"type": "UNIT", "text": "bags"},
            {"type": "ITEM", "text": "Golden Penny garri"},
            {"type": "PRICE", "text": "₦18,000"},
            {"type": "UNIT", "text": "bag"},
        ],
    },
    {
        "language": "pcm",
        "note": "I spend ₦5,000 take buy gen fuel",
        "spans": [
            {"type": "AMOUNT", "text": "₦5,000"},
            {"type": "ITEM", "text": "gen fuel"},
        ],
    },
    {
        "language": "en",
        "note": "Customer bought half crate Malta Guinness at 600 each, total 3,000 naira",
        "spans": [
            {"type": "QTY", "text": "half"},
            {"type": "UNIT", "text": "crate"},
            {"type": "ITEM", "text": "Malta Guinness"},
            {"type": "PRICE", "text": "600"},
            {"type": "AMOUNT", "text": "3,000 naira"},
        ],
    },
)

GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "required": ["spans"],
    "properties": {
        "spans": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "required": ["type", "text"],
                "properties": {
                    "type": {
                        "type": "STRING",
                        "enum": list(ENTITY_TYPES),
                    },
                    "text": {"type": "STRING"},
                },
            },
        }
    },
}

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", flags=re.DOTALL | re.IGNORECASE)


class MissingLLMDependencyError(ImportError):
    """Raised when an optional LLM extra (``google-genai`` / ``ollama``) is missing."""


def guard_experiment_env(
    *,
    app_env: str | None = None,
    llm_comparison_enabled: str | bool | None = None,
) -> None:
    """Enforce NFR5 / E12-S4: refuse external LLM calls outside ``APP_ENV=experiment``.

    Raises ``RuntimeError`` immediately unless BOTH:
    1. ``APP_ENV == "experiment"``
    2. ``LLM_COMPARISON_ENABLED`` is ``"true"`` (case-insensitive) or ``True``

    This guarantees the LLM comparison client can never run in ``development`` or
    ``production`` deployments where trader notes must stay on-host (thesis 3.9, NFR5).
    """
    resolved_env = (
        (os.environ.get("APP_ENV", "development") if app_env is None else str(app_env))
        .strip()
        .lower()
    )

    if llm_comparison_enabled is None:
        resolved_enabled = os.environ.get("LLM_COMPARISON_ENABLED", "false").strip().lower()
    elif isinstance(llm_comparison_enabled, bool):
        resolved_enabled = "true" if llm_comparison_enabled else "false"
    else:
        resolved_enabled = str(llm_comparison_enabled).strip().lower()

    if resolved_env != "experiment" or resolved_enabled != "true":
        msg = (
            "NFR5 / E12-S4 guard: LLM extraction client refuses to run unless "
            "APP_ENV=experiment AND LLM_COMPARISON_ENABLED=true "
            f"(got APP_ENV={resolved_env!r}, LLM_COMPARISON_ENABLED={resolved_enabled!r})."
        )
        raise RuntimeError(msg)


def assert_note_privacy_eligible(note: Mapping[str, Any]) -> None:
    """Enforce thesis 3.9: only synthetic or consented & anonymised notes may be sent."""
    source = str(note.get("source", "")).strip().lower()
    if source not in ALLOWED_PRIVACY_SOURCES:
        msg = (
            f"Privacy guard (thesis 3.9): refusing to send note with source={source!r}. "
            f"Allowed: {sorted(ALLOWED_PRIVACY_SOURCES)}."
        )
        raise ValueError(msg)
    if note.get("anonymised") is False or note.get("anonymized") is False:
        msg = "Privacy guard (thesis 3.9): refusing to send non-anonymised note to external LLM."
        raise ValueError(msg)
    if source in {"collected", "collected_consented"} and note.get("consented") is False:
        msg = (
            "Privacy guard (thesis 3.9): refusing to send unconsented trader note to external LLM."
        )
        raise ValueError(msg)


def build_extraction_prompt(note_text: str) -> str:
    """Build the structured JSON extraction prompt with definitions and 5 worked examples."""
    lines: list[str] = [
        "You are an information extraction system for Nigerian retail shop notes written in "
        "English, Nigerian Pidgin, or a mix of both.",
        "Extract every entity span from the input note using ONLY these five entity types:",
    ]
    for ent_type in ENTITY_TYPES:
        lines.append(f"- {ent_type}: {ENTITY_DEFINITIONS[ent_type]}")

    lines.extend(
        [
            "",
            "Rules:",
            ('- Return valid JSON only matching: {"spans": [{"type": "...", "text": "..."}]}.'),
            '- Each "text" MUST be an exact verbatim substring copied from the input note.',
            "- Preserve the order of spans as they appear in the note.",
            "- Do not label words like 'each', 'per', 'of', 'at', 'for', or note types.",
            "",
            "Worked examples:",
        ]
    )

    for idx, example in enumerate(FEW_SHOT_EXAMPLES, start=1):
        expected_json = json.dumps({"spans": example["spans"]}, ensure_ascii=False)
        lines.append(f"Example {idx} ({example['language']}):")
        lines.append(f"Note: {example['note']}")
        lines.append(f"Output: {expected_json}")

    lines.extend(
        [
            "",
            "Now extract entities from this note:",
            f"Note: {note_text}",
            "Output:",
        ]
    )
    return "\n".join(lines)


def parse_llm_json_response(
    raw_text: str,
    note_text: str,
) -> list[dict[str, Any]]:
    """Parse structured JSON LLM output and locate exact character spans in ``note_text``."""
    stripped = raw_text.strip()
    if not stripped:
        return []

    fence_match = _FENCE_RE.search(stripped)
    candidate = fence_match.group(1).strip() if fence_match else stripped

    parsed: Any = json.loads(candidate)
    raw_spans: Sequence[Any]
    if isinstance(parsed, dict) and isinstance(parsed.get("spans"), list):
        raw_spans = parsed["spans"]
    elif isinstance(parsed, list):
        raw_spans = parsed
    else:
        return []

    valid_dicts = [item for item in raw_spans if isinstance(item, Mapping)]
    return locate_text_spans(note_text, valid_dicts)


def _import_google_genai() -> Any:
    """Lazily import ``google.genai`` with clear installation guidance."""
    try:
        from google import genai  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "google-genai is required for Gemini comparison experiments. "
            "Install the llm extra with: `cd services/ml && uv sync --extra llm`."
        )
        raise MissingLLMDependencyError(msg) from exc
    return genai


def _import_ollama() -> Any:
    """Lazily import ``ollama`` for the local fallback experiment."""
    try:
        import ollama  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "ollama is required for the local Ollama fallback experiment. "
            "Install the llm extra with: `cd services/ml && uv sync --extra llm`."
        )
        raise MissingLLMDependencyError(msg) from exc
    return ollama


class GeminiExtractor:
    """Experiment-only Gemini Flash extractor with NFR5 guard and token/latency logging."""

    def __init__(
        self,
        *,
        model_name: str = DEFAULT_GEMINI_MODEL,
        api_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        guard_experiment_env()
        self.model_name = model_name
        self._client = client
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip() or None

    def _get_client(self) -> Any:
        guard_experiment_env()
        if self._client is not None:
            return self._client
        genai = _import_google_genai()
        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def extract_note(
        self,
        note: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Run Gemini Flash on one privacy-checked note and align outputs to BIO tags."""
        guard_experiment_env()
        assert_note_privacy_eligible(note)

        text = str(note["text"])
        if "tokens" in note and note["tokens"]:
            tokens = [str(tok) for tok in note["tokens"]]
            raw_offsets = note.get("token_spans")
            offsets: list[tuple[int, int]] | None = (
                [(int(s), int(e)) for s, e in raw_offsets] if raw_offsets else None
            )
        else:
            tokens, offsets = tokenize_with_offsets(text)

        prompt = build_extraction_prompt(text)
        client = self._get_client()

        t0 = time.perf_counter()
        response = client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config={
                "temperature": 0.0,
                "response_mime_type": "application/json",
                "response_schema": GEMINI_RESPONSE_SCHEMA,
            },
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0

        raw_text = str(getattr(response, "text", "") or "")
        usage = getattr(response, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        resolved_model_version = str(getattr(response, "model_version", None) or self.model_name)
        run_date = datetime.now(UTC).date().isoformat()

        located_spans = parse_llm_json_response(raw_text, text)
        pred_tags = spans_to_bio_tags(text, tokens, located_spans, token_offsets=offsets)

        language = str(note.get("language", "en"))
        if language not in ALLOWED_LANGUAGES:
            msg = f"Out-of-scope language {language!r}. Allowed: {ALLOWED_LANGUAGES}."
            raise ValueError(msg)

        return {
            "note_id": str(note.get("note_id", "")),
            "text": text,
            "language": language,
            "source": str(note.get("source", "synthetic")),
            "tokens": tokens,
            "gold_tags": list(note.get("bio_tags", [])),
            "pred_tags": pred_tags,
            "pred_spans": located_spans,
            "model_name": "gemini_flash",
            "model_version": resolved_model_version,
            "run_date": run_date,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": float(latency_ms),
            "backend": "gemini_flash",
        }

    def extract_batch(
        self,
        notes: Sequence[Mapping[str, Any]],
        *,
        sleep_seconds: float = 0.0,
    ) -> list[dict[str, Any]]:
        """Run Gemini extraction across a batch of notes with optional free-tier pacing."""
        guard_experiment_env()
        results: list[dict[str, Any]] = []
        for idx, note in enumerate(notes):
            results.append(self.extract_note(note))
            if sleep_seconds > 0.0 and idx + 1 < len(notes):
                time.sleep(sleep_seconds)
        return results


class OllamaFallbackExtractor:
    """Local Ollama fallback extractor reported separately from Gemini (thesis 3.2.4, E07-S2)."""

    def __init__(
        self,
        *,
        model_name: str = DEFAULT_OLLAMA_MODEL,
        client: Any | None = None,
    ) -> None:
        guard_experiment_env()
        self.model_name = model_name
        self._client = client

    def _get_client(self) -> Any:
        guard_experiment_env()
        if self._client is not None:
            return self._client
        return _import_ollama()

    def extract_note(self, note: Mapping[str, Any]) -> dict[str, Any]:
        """Run local Ollama structured extraction on one note (reported separately)."""
        guard_experiment_env()
        assert_note_privacy_eligible(note)

        text = str(note["text"])
        if "tokens" in note and note["tokens"]:
            tokens = [str(tok) for tok in note["tokens"]]
            raw_offsets = note.get("token_spans")
            offsets: list[tuple[int, int]] | None = (
                [(int(s), int(e)) for s, e in raw_offsets] if raw_offsets else None
            )
        else:
            tokens, offsets = tokenize_with_offsets(text)

        prompt = build_extraction_prompt(text)
        client = self._get_client()

        t0 = time.perf_counter()
        response = client.generate(
            model=self.model_name,
            prompt=prompt,
            format="json",
            options={"temperature": 0.0},
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0

        raw_text = str(
            response.get("response", "")
            if isinstance(response, Mapping)
            else getattr(response, "response", "")
        )
        tokens_in = int(
            response.get("prompt_eval_count", 0)
            if isinstance(response, Mapping)
            else getattr(response, "prompt_eval_count", 0) or 0
        )
        tokens_out = int(
            response.get("eval_count", 0)
            if isinstance(response, Mapping)
            else getattr(response, "eval_count", 0) or 0
        )
        run_date = datetime.now(UTC).date().isoformat()

        located_spans = parse_llm_json_response(raw_text, text)
        pred_tags = spans_to_bio_tags(text, tokens, located_spans, token_offsets=offsets)

        return {
            "note_id": str(note.get("note_id", "")),
            "text": text,
            "language": str(note.get("language", "en")),
            "source": str(note.get("source", "synthetic")),
            "tokens": tokens,
            "gold_tags": list(note.get("bio_tags", [])),
            "pred_tags": pred_tags,
            "pred_spans": located_spans,
            "model_name": f"ollama_{self.model_name}",
            "model_version": self.model_name,
            "run_date": run_date,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": float(latency_ms),
            "backend": "ollama_fallback",
        }


def _load_notes_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.expanduser().resolve().read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            records.append(json.loads(stripped))
    return records


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run experiment-only Gemini Flash (or local Ollama fallback) extraction baseline "
            "(E07-S2, NFR5). Refuses to run unless APP_ENV=experiment & "
            "LLM_COMPARISON_ENABLED=true."
        )
    )
    parser.add_argument("--input", type=Path, required=True, help="Input test notes JSONL file.")
    parser.add_argument(
        "--output-jsonl", type=Path, required=True, help="Output predictions JSONL."
    )
    parser.add_argument(
        "--summary-out", type=Path, default=None, help="Optional cost/latency JSON."
    )
    parser.add_argument("--backend", choices=("gemini", "ollama"), default="gemini")
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    parser.add_argument(
        "--price-per-1m-input", type=float, default=DEFAULT_GEMINI_FLASH_INPUT_USD_PER_1M
    )
    parser.add_argument(
        "--price-per-1m-output", type=float, default=DEFAULT_GEMINI_FLASH_OUTPUT_USD_PER_1M
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.extraction.llm_gemini``."""
    guard_experiment_env()
    args = _build_parser().parse_args(argv)
    notes = _load_notes_jsonl(args.input)

    if args.backend == "gemini":
        extractor = GeminiExtractor(model_name=args.model or DEFAULT_GEMINI_MODEL)
        predictions = extractor.extract_batch(notes, sleep_seconds=args.sleep_seconds)
    else:
        fallback = OllamaFallbackExtractor(model_name=args.model or DEFAULT_OLLAMA_MODEL)
        predictions = [fallback.extract_note(note) for note in notes]

    out_path = args.output_jsonl.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        "\n".join(json.dumps(rec, ensure_ascii=False) for rec in predictions)
        + ("\n" if predictions else ""),
        encoding="utf-8",
    )

    default_model = DEFAULT_GEMINI_MODEL if args.backend == "gemini" else DEFAULT_OLLAMA_MODEL
    summary: dict[str, Any] = {
        "backend": args.backend,
        "model": args.model or default_model,
        "run_date": datetime.now(UTC).date().isoformat(),
        "latency": compute_latency_stats([float(r["latency_ms"]) for r in predictions])
        if predictions
        else {},
        "cost_eq_3_7": compute_c1000_from_records(
            predictions,
            price_per_1m_input=args.price_per_1m_input,
            price_per_1m_output=args.price_per_1m_output,
        )
        if predictions and args.backend == "gemini"
        else None,
    }
    if args.summary_out is not None:
        summary_path = args.summary_out.expanduser().resolve()
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    print(f"Wrote {len(predictions)} predictions to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
