"""Extraction prediction scoring and error analysis (E07-S3, thesis Section 3.7.2).

Scores saved extraction predictions (CSV or JSONL) identically across AfroXLMR
and prompted Gemini Flash:
- Overall micro entity-level precision, recall, F1 (Equations 3.4-3.6, exact type
  and exact boundary matching via ``bio.exact_entity_f1`` / ``seqeval``).
- Per-entity breakdown (``ITEM``, ``QTY``, ``UNIT``, ``PRICE``, ``AMOUNT``).
- Per-language breakdown (``en``, ``pcm``, ``mixed``).
- Per-source breakdown (``synthetic``, ``collected``).
- Median and p95 latency (NFR2 2-second target) plus recorded hardware info.
- Error examples export for Chapter 4 qualitative error analysis.

Run as ``python -m pipelines.extraction.score --predictions preds.csv --output-json metrics.json``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pipelines.extraction.bio import (
    ENTITY_TYPES,
    bio_tags_to_spans,
    exact_entity_f1,
    extract_bio_chunks,
    tokenize_with_offsets,
)
from pipelines.extraction.cost import compute_latency_stats

PREDICTION_CSV_COLUMNS: tuple[str, ...] = (
    "note_id",
    "text",
    "language",
    "source",
    "tokens",
    "gold_tags",
    "pred_tags",
    "latency_ms",
    "tokens_in",
    "tokens_out",
    "model_name",
    "model_version",
)


def detect_hardware_info() -> str:
    """Capture a concise, human-readable hardware string for Chapter 4 tables (E07-S3)."""
    machine = platform.machine() or "unknown-arch"
    system = platform.system() or "unknown-os"
    processor = platform.processor() or machine
    cpus = os.cpu_count() or 1
    return f"{system} {machine} ({processor}, {cpus} CPUs)"


def _parse_sequence_field(raw: Any) -> list[str]:
    """Parse a JSON list, Python list, or whitespace-delimited string into ``list[str]``."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("["):
        parsed = json.loads(text)
        if not isinstance(parsed, list):
            msg = f"Expected JSON list, got {type(parsed).__name__}."
            raise ValueError(msg)
        return [str(x) for x in parsed]
    return text.split()


def _normalize_prediction_record(raw: Mapping[str, Any], index: int) -> dict[str, Any]:
    """Normalise a CSV or JSONL prediction row into a standard dict."""
    text = str(raw.get("text", ""))
    tokens = _parse_sequence_field(raw.get("tokens"))
    if not tokens and text:
        tokens, _ = tokenize_with_offsets(text)

    gold_raw = raw.get("gold_tags")
    if gold_raw is None:
        gold_raw = raw.get("true_tags")
    if gold_raw is None:
        gold_raw = raw.get("bio_tags")
    gold_tags = _parse_sequence_field(gold_raw)

    pred_raw = raw.get("pred_tags")
    if pred_raw is None:
        pred_raw = raw.get("predicted_tags")
    pred_tags = _parse_sequence_field(pred_raw)

    if len(gold_tags) != len(pred_tags):
        msg = (
            f"Record {raw.get('note_id', index)}: gold_tags length ({len(gold_tags)}) "
            f"!= pred_tags length ({len(pred_tags)})."
        )
        raise ValueError(msg)
    if tokens and len(tokens) != len(gold_tags):
        msg = (
            f"Record {raw.get('note_id', index)}: tokens length ({len(tokens)}) "
            f"!= gold_tags length ({len(gold_tags)})."
        )
        raise ValueError(msg)

    latency_val: float | None = None
    raw_latency = raw.get("latency_ms")
    if raw_latency is not None and str(raw_latency).strip() != "":
        latency_val = float(raw_latency)

    tokens_in: int | None = None
    if raw.get("tokens_in") is not None and str(raw.get("tokens_in")).strip() != "":
        tokens_in = int(float(raw["tokens_in"]))

    tokens_out: int | None = None
    if raw.get("tokens_out") is not None and str(raw.get("tokens_out")).strip() != "":
        tokens_out = int(float(raw["tokens_out"]))

    return {
        "note_id": str(raw.get("note_id") or f"note_{index + 1:04d}"),
        "text": text,
        "language": str(raw.get("language") or "unknown").strip().lower(),
        "source": str(raw.get("source") or "unknown").strip().lower(),
        "tokens": tokens,
        "gold_tags": gold_tags,
        "pred_tags": pred_tags,
        "latency_ms": latency_val,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model_name": str(raw.get("model_name") or ""),
        "model_version": str(raw.get("model_version") or ""),
    }


def load_predictions(path: Path) -> list[dict[str, Any]]:
    """Load saved extraction predictions from CSV or JSONL (E07-S3)."""
    resolved = path.expanduser().resolve()
    suffix = resolved.suffix.lower()
    if suffix == ".csv":
        with resolved.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            return [_normalize_prediction_record(row, idx) for idx, row in enumerate(reader)]

    if suffix == ".json":
        parsed = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(parsed, list):
            msg = f"Expected JSON list of prediction records in {resolved}."
            raise ValueError(msg)
        return [_normalize_prediction_record(row, idx) for idx, row in enumerate(parsed)]

    # Default: JSONL
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(resolved.read_text(encoding="utf-8").splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        records.append(_normalize_prediction_record(json.loads(stripped), idx))
    return records


def write_predictions_csv(
    records: Sequence[Mapping[str, Any]],
    output_path: Path,
) -> Path:
    """Write one-row-per-note extraction predictions CSV (thesis Section 3.7.5)."""
    out = output_path.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(PREDICTION_CSV_COLUMNS))
        writer.writeheader()
        for idx, rec in enumerate(records):
            norm = _normalize_prediction_record(rec, idx)
            writer.writerow(
                {
                    "note_id": norm["note_id"],
                    "text": norm["text"],
                    "language": norm["language"],
                    "source": norm["source"],
                    "tokens": json.dumps(norm["tokens"], ensure_ascii=False),
                    "gold_tags": json.dumps(norm["gold_tags"], ensure_ascii=False),
                    "pred_tags": json.dumps(norm["pred_tags"], ensure_ascii=False),
                    "latency_ms": "" if norm["latency_ms"] is None else f"{norm['latency_ms']:.3f}",
                    "tokens_in": "" if norm["tokens_in"] is None else str(norm["tokens_in"]),
                    "tokens_out": "" if norm["tokens_out"] is None else str(norm["tokens_out"]),
                    "model_name": norm["model_name"],
                    "model_version": norm["model_version"],
                }
            )
    return out


def _group_scores(
    records: Sequence[dict[str, Any]],
    key: str,
    *,
    use_seqeval: bool,
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[str(rec[key])].append(rec)

    results: dict[str, dict[str, Any]] = {}
    for group_val in sorted(grouped.keys()):
        sub = grouped[group_val]
        scores = exact_entity_f1(
            [r["gold_tags"] for r in sub],
            [r["pred_tags"] for r in sub],
            use_seqeval=use_seqeval,
        )
        results[group_val] = {
            "n_notes": len(sub),
            "precision": scores["precision"],
            "recall": scores["recall"],
            "f1": scores["f1"],
            "support": scores["support"],
            "tp": scores["tp"],
            "fp": scores["fp"],
            "fn": scores["fn"],
        }
    return results


def _collect_error_examples(
    records: Sequence[dict[str, Any]],
    *,
    max_errors: int,
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for rec in records:
        gold_chunks = set(extract_bio_chunks(rec["gold_tags"]))
        pred_chunks = set(extract_bio_chunks(rec["pred_tags"]))
        if gold_chunks == pred_chunks:
            continue

        text = rec["text"]
        tokens = rec["tokens"]
        if text and tokens:
            gold_spans = bio_tags_to_spans(text, tokens, rec["gold_tags"])
            pred_spans = bio_tags_to_spans(text, tokens, rec["pred_tags"])
        else:
            gold_spans = [
                {"type": t, "start_tok": s, "end_tok": e, "text": " ".join(tokens[s:e])}
                for t, s, e in sorted(gold_chunks, key=lambda c: (c[1], c[2], c[0]))
            ]
            pred_spans = [
                {"type": t, "start_tok": s, "end_tok": e, "text": " ".join(tokens[s:e])}
                for t, s, e in sorted(pred_chunks, key=lambda c: (c[1], c[2], c[0]))
            ]

        fp_list = [
            {"type": t, "start_tok": s, "end_tok": e, "text": " ".join(tokens[s:e])}
            for t, s, e in sorted(pred_chunks - gold_chunks, key=lambda c: (c[1], c[2], c[0]))
        ]
        fn_list = [
            {"type": t, "start_tok": s, "end_tok": e, "text": " ".join(tokens[s:e])}
            for t, s, e in sorted(gold_chunks - pred_chunks, key=lambda c: (c[1], c[2], c[0]))
        ]
        errors.append(
            {
                "note_id": rec["note_id"],
                "text": text,
                "language": rec["language"],
                "source": rec["source"],
                "gold_spans": gold_spans,
                "pred_spans": pred_spans,
                "false_positives": fp_list,
                "false_negatives": fn_list,
            }
        )
        if len(errors) >= max_errors:
            break
    return errors


def score_predictions(
    records: Sequence[Mapping[str, Any]],
    *,
    model_name: str | None = None,
    hardware: str | None = None,
    max_error_examples: int = 50,
    use_seqeval: bool = True,
) -> dict[str, Any]:
    """Score saved extraction predictions overall, per entity, per language, and per source.

    Implements E07-S3 (thesis Section 3.7.2, Table 3.12).
    """
    normalized = [_normalize_prediction_record(r, idx) for idx, r in enumerate(records)]
    if not normalized:
        msg = "Cannot score empty predictions."
        raise ValueError(msg)

    y_true = [r["gold_tags"] for r in normalized]
    y_pred = [r["pred_tags"] for r in normalized]
    overall_raw = exact_entity_f1(y_true, y_pred, use_seqeval=use_seqeval)

    per_entity = {
        ent: overall_raw["per_entity"][ent]
        for ent in ENTITY_TYPES
        if ent in overall_raw["per_entity"]
    }
    per_language = _group_scores(normalized, "language", use_seqeval=use_seqeval)
    per_source = _group_scores(normalized, "source", use_seqeval=use_seqeval)

    latencies = [float(r["latency_ms"]) for r in normalized if r["latency_ms"] is not None]
    latency_stats = compute_latency_stats(latencies) if latencies else None

    errors = _collect_error_examples(normalized, max_errors=max_error_examples)
    resolved_model = model_name or normalized[0]["model_name"] or "unknown"

    return {
        "model_name": resolved_model,
        "n_notes": len(normalized),
        "scorer": overall_raw["scorer"],
        "hardware": hardware or detect_hardware_info(),
        "overall": {
            "precision": overall_raw["precision"],
            "recall": overall_raw["recall"],
            "f1": overall_raw["f1"],
            "support": overall_raw["support"],
            "tp": overall_raw["tp"],
            "fp": overall_raw["fp"],
            "fn": overall_raw["fn"],
        },
        "per_entity": per_entity,
        "per_language": per_language,
        "per_source": per_source,
        "latency": latency_stats,
        "n_error_notes": sum(
            1
            for r in normalized
            if set(extract_bio_chunks(r["gold_tags"])) != set(extract_bio_chunks(r["pred_tags"]))
        ),
        "error_examples": errors,
    }


def export_error_examples(
    error_examples: Sequence[Mapping[str, Any]],
    output_path: Path,
) -> Path:
    """Export error examples as JSONL or CSV for Chapter 4 error analysis."""
    out = output_path.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() == ".csv":
        fieldnames = [
            "note_id",
            "language",
            "source",
            "text",
            "gold_spans",
            "pred_spans",
            "false_positives",
            "false_negatives",
        ]
        with out.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for err in error_examples:
                writer.writerow(
                    {
                        "note_id": err["note_id"],
                        "language": err["language"],
                        "source": err["source"],
                        "text": err["text"],
                        "gold_spans": json.dumps(err["gold_spans"], ensure_ascii=False),
                        "pred_spans": json.dumps(err["pred_spans"], ensure_ascii=False),
                        "false_positives": json.dumps(err["false_positives"], ensure_ascii=False),
                        "false_negatives": json.dumps(err["false_negatives"], ensure_ascii=False),
                    }
                )
        return out

    out.write_text(
        json.dumps(list(error_examples), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Score saved extraction predictions CSV/JSONL overall, per entity, per language, "
            "per source, and export error examples (E07-S3)."
        )
    )
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--errors-out", type=Path, default=None)
    parser.add_argument("--model-name", type=str, default=None)
    parser.add_argument("--hardware", type=str, default=None)
    parser.add_argument("--max-errors", type=int, default=50)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.extraction.score``."""
    args = _build_parser().parse_args(argv)
    records = load_predictions(args.predictions)
    report = score_predictions(
        records,
        model_name=args.model_name,
        hardware=args.hardware,
        max_error_examples=args.max_errors,
    )

    out_json = args.output_json.expanduser().resolve()
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if args.errors_out is not None:
        export_error_examples(report["error_examples"], args.errors_out)

    overall = report["overall"]
    print(
        f"Scored {report['n_notes']} notes ({report['model_name']}, {report['scorer']}): "
        f"P={overall['precision']:.4f}, R={overall['recall']:.4f}, F1={overall['f1']:.4f}, "
        f"errors={report['n_error_notes']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
