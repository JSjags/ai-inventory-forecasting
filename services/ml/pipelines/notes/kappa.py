"""Inter-annotator agreement (Cohen's kappa & entity-level F1) and adjudication report.

Implements E06-S5 (thesis Section 3.5.5, Equation 3.1, ``docs/MULTILINGUAL.md`` §3,
``contracts/assumptions.yaml`` A3):
- Computes token-level **Cohen's kappa** (Equation 3.1: ``kappa = (p_o - p_e) / (1 - p_e)``).
- Computes entity-level **Cohen's kappa** and exact-match **micro-F1** (plus
  per-entity-type precision/recall/F1) across BIO spans.
- Flags when token-level Cohen's kappa falls below the thesis threshold
  ``0.80`` (Assumption A3).
- Produces a structured disagreement report for researcher adjudication.
- Supports both project JSONL annotation files and Label Studio JSON exports.

Run as ``python -m pipelines.notes.kappa --annotator-a a.jsonl --annotator-b b.jsonl``.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pipelines.notes.generate_synthetic import ENTITY_TYPES, tokenize_with_spans

DEFAULT_KAPPA_THRESHOLD = 0.80  # Thesis Section 3.5.5, Assumption A3


@dataclass(frozen=True, slots=True)
class EntitySpan:
    """Token-indexed entity span extracted from BIO tags."""

    start_tok: int
    end_tok: int  # exclusive
    label: str
    text: str


@dataclass(frozen=True, slots=True)
class AgreementReport:
    """Structured inter-annotator agreement summary (thesis Equation 3.1, E06-S5)."""

    n_notes_compared: int
    n_tokens_compared: int
    token_observed_agreement: float
    token_expected_agreement: float
    token_kappa: float
    entity_kappa: float
    entity_precision: float
    entity_recall: float
    entity_f1: float
    per_entity_f1: dict[str, float]
    threshold: float
    meets_threshold: bool
    warning: str | None
    n_disagreeing_notes: int
    disagreements: list[dict[str, Any]]


def cohens_kappa(
    labels_a: Sequence[str],
    labels_b: Sequence[str],
) -> tuple[float, float, float]:
    """Compute Cohen's kappa (thesis Equation 3.1) returning ``(kappa, p_o, p_e)``.

    Equation 3.1::

        kappa = (p_o - p_e) / (1 - p_e)

    where ``p_o`` is observed agreement and ``p_e`` is expected chance agreement
    from the two annotators' marginal label distributions.
    """
    if len(labels_a) != len(labels_b):
        msg = f"Label sequence length mismatch: {len(labels_a)} vs {len(labels_b)}."
        raise ValueError(msg)
    n = len(labels_a)
    if n == 0:
        msg = "Cannot compute Cohen's kappa on empty label sequences."
        raise ValueError(msg)

    matches = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a == b)
    p_o = matches / n

    counts_a = Counter(labels_a)
    counts_b = Counter(labels_b)
    all_labels = set(counts_a.keys()) | set(counts_b.keys())
    p_e = sum((counts_a[lbl] / n) * (counts_b[lbl] / n) for lbl in all_labels)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if abs(1.0 - p_o) < 1e-12 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    return float(kappa), float(p_o), float(p_e)


def extract_bio_entities(tokens: Sequence[str], bio_tags: Sequence[str]) -> list[EntitySpan]:
    """Extract contiguous ``EntitySpan`` objects from a BIO tag sequence."""
    if len(tokens) != len(bio_tags):
        msg = f"tokens ({len(tokens)}) and bio_tags ({len(bio_tags)}) lengths must match."
        raise ValueError(msg)

    spans: list[EntitySpan] = []
    cur_label: str | None = None
    cur_start = 0

    for idx, tag in enumerate(bio_tags):
        if tag.startswith("B-"):
            if cur_label is not None:
                spans.append(EntitySpan(cur_start, idx, cur_label, " ".join(tokens[cur_start:idx])))
            cur_label = tag[2:]
            cur_start = idx
        elif tag.startswith("I-"):
            ent = tag[2:]
            if cur_label != ent:
                if cur_label is not None:
                    spans.append(
                        EntitySpan(cur_start, idx, cur_label, " ".join(tokens[cur_start:idx]))
                    )
                cur_label = ent
                cur_start = idx
        else:
            if cur_label is not None:
                spans.append(EntitySpan(cur_start, idx, cur_label, " ".join(tokens[cur_start:idx])))
                cur_label = None

    if cur_label is not None:
        spans.append(EntitySpan(cur_start, len(tokens), cur_label, " ".join(tokens[cur_start:])))
    return spans


def compute_agreement(
    annotations_a: Sequence[Mapping[str, Any]],
    annotations_b: Sequence[Mapping[str, Any]],
    *,
    threshold: float = DEFAULT_KAPPA_THRESHOLD,
) -> AgreementReport:
    """Compute token-level and entity-level Cohen's kappa, entity F1, and disagreement report."""
    map_a = {str(rec["note_id"]): rec for rec in annotations_a}
    map_b = {str(rec["note_id"]): rec for rec in annotations_b}
    shared_ids = sorted(set(map_a.keys()) & set(map_b.keys()))
    if not shared_ids:
        msg = "No overlapping note_id values found between annotator A and annotator B."
        raise ValueError(msg)

    all_tags_a: list[str] = []
    all_tags_b: list[str] = []

    entity_labels_a: list[str] = []
    entity_labels_b: list[str] = []

    tp_total = 0
    fp_total = 0
    fn_total = 0
    tp_by_type: Counter[str] = Counter()
    fp_by_type: Counter[str] = Counter()
    fn_by_type: Counter[str] = Counter()

    disagreements: list[dict[str, Any]] = []

    for note_id in shared_ids:
        rec_a = map_a[note_id]
        rec_b = map_b[note_id]

        tokens_a = list(rec_a["tokens"])
        tokens_b = list(rec_b["tokens"])
        tags_a = list(rec_a["bio_tags"])
        tags_b = list(rec_b["bio_tags"])

        if tokens_a != tokens_b:
            msg = f"Tokenisation mismatch on note_id='{note_id}': {tokens_a} vs {tokens_b}"
            raise ValueError(msg)
        if len(tags_a) != len(tokens_a) or len(tags_b) != len(tokens_b):
            msg = f"BIO tag length mismatch on note_id='{note_id}'."
            raise ValueError(msg)

        all_tags_a.extend(tags_a)
        all_tags_b.extend(tags_b)

        spans_a = extract_bio_entities(tokens_a, tags_a)
        spans_b = extract_bio_entities(tokens_b, tags_b)

        # Boundary-keyed mapping for entity-level Cohen's kappa
        span_map_a = {(s.start_tok, s.end_tok): s.label for s in spans_a}
        span_map_b = {(s.start_tok, s.end_tok): s.label for s in spans_b}
        for boundary in sorted(set(span_map_a.keys()) | set(span_map_b.keys())):
            entity_labels_a.append(span_map_a.get(boundary, "O"))
            entity_labels_b.append(span_map_b.get(boundary, "O"))

        set_a = {(s.start_tok, s.end_tok, s.label) for s in spans_a}
        set_b = {(s.start_tok, s.end_tok, s.label) for s in spans_b}

        matched = set_a & set_b
        only_a = sorted(set_a - set_b)
        only_b = sorted(set_b - set_a)

        tp_total += len(matched)
        fn_total += len(only_a)
        fp_total += len(only_b)
        for _, _, lbl in matched:
            tp_by_type[lbl] += 1
        for _, _, lbl in only_a:
            fn_by_type[lbl] += 1
        for _, _, lbl in only_b:
            fp_by_type[lbl] += 1

        tok_diffs = [
            {
                "index": idx,
                "token": tok,
                "annotator_a": ta,
                "annotator_b": tb,
            }
            for idx, (tok, ta, tb) in enumerate(zip(tokens_a, tags_a, tags_b, strict=True))
            if ta != tb
        ]
        if tok_diffs or only_a or only_b:
            disagreements.append(
                {
                    "note_id": note_id,
                    "text": str(rec_a.get("text", " ".join(tokens_a))),
                    "token_disagreements": tok_diffs,
                    "entity_disagreements": {
                        "only_in_a": [
                            {
                                "start_tok": s,
                                "end_tok": e,
                                "label": lbl,
                                "text": " ".join(tokens_a[s:e]),
                            }
                            for s, e, lbl in only_a
                        ],
                        "only_in_b": [
                            {
                                "start_tok": s,
                                "end_tok": e,
                                "label": lbl,
                                "text": " ".join(tokens_b[s:e]),
                            }
                            for s, e, lbl in only_b
                        ],
                    },
                }
            )

    token_kappa, token_po, token_pe = cohens_kappa(all_tags_a, all_tags_b)
    if entity_labels_a:
        entity_kappa, _, _ = cohens_kappa(entity_labels_a, entity_labels_b)
    else:
        entity_kappa = 1.0

    precision = tp_total / (tp_total + fp_total) if (tp_total + fp_total) > 0 else 1.0
    recall = tp_total / (tp_total + fn_total) if (tp_total + fn_total) > 0 else 1.0
    entity_f1 = (
        (2.0 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    )

    per_entity_f1: dict[str, float] = {}
    for ent in ENTITY_TYPES:
        tp_e = tp_by_type[ent]
        fp_e = fp_by_type[ent]
        fn_e = fn_by_type[ent]
        denom = 2 * tp_e + fp_e + fn_e
        if denom > 0:
            per_entity_f1[ent] = float((2 * tp_e) / denom)

    meets = token_kappa >= threshold
    warning: str | None = None
    if not meets:
        warning = (
            f"WARNING (A3 / thesis 3.5.5): Token-level Cohen's kappa ({token_kappa:.4f}) "
            f"is below the required threshold of {threshold:.2f}. "
            f"Review {len(disagreements)} disagreeing note(s) and refine ANNOTATION_GUIDELINES.md."
        )

    return AgreementReport(
        n_notes_compared=len(shared_ids),
        n_tokens_compared=len(all_tags_a),
        token_observed_agreement=token_po,
        token_expected_agreement=token_pe,
        token_kappa=token_kappa,
        entity_kappa=entity_kappa,
        entity_precision=float(precision),
        entity_recall=float(recall),
        entity_f1=float(entity_f1),
        per_entity_f1=per_entity_f1,
        threshold=float(threshold),
        meets_threshold=meets,
        warning=warning,
        n_disagreeing_notes=len(disagreements),
        disagreements=disagreements,
    )


def convert_label_studio_export(tasks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Convert Label Studio JSON export tasks into tokenised BIO annotation records."""
    records: list[dict[str, Any]] = []
    for task in tasks:
        data = task.get("data", {})
        text = str(data.get("text", ""))
        note_id = str(data.get("note_id") or task.get("id") or len(records) + 1)

        tokens, token_spans = tokenize_with_spans(text)
        bio_tags = ["O"] * len(tokens)

        annotations = task.get("annotations", [])
        if annotations:
            results = annotations[0].get("result", [])
            for item in results:
                val = item.get("value", {})
                labels = val.get("labels", [])
                if not labels:
                    continue
                label = str(labels[0])
                start = int(val["start"])
                end = int(val["end"])
                matched = [
                    idx
                    for idx, (t_start, t_end) in enumerate(token_spans)
                    if t_end > start and t_start < end
                ]
                for pos, tok_idx in enumerate(matched):
                    bio_tags[tok_idx] = f"B-{label}" if pos == 0 else f"I-{label}"

        records.append(
            {
                "note_id": note_id,
                "text": text,
                "tokens": tokens,
                "token_spans": token_spans,
                "bio_tags": bio_tags,
            }
        )
    return records


def load_annotations(path: Path) -> list[dict[str, Any]]:
    """Load annotations from either a JSONL file or a Label Studio JSON export array."""
    raw_text = path.expanduser().resolve().read_text(encoding="utf-8").strip()
    if not raw_text:
        return []
    if raw_text.startswith("["):
        parsed = json.loads(raw_text)
        if not isinstance(parsed, list):
            msg = f"Expected JSON array in {path}."
            raise ValueError(msg)
        if parsed and isinstance(parsed[0], dict) and "annotations" in parsed[0]:
            return convert_label_studio_export(parsed)
        return [dict(item) for item in parsed]

    records: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        records.append(json.loads(stripped))
    return records


def write_disagreement_report(report: AgreementReport, output_path: Path) -> Path:
    """Write the full agreement metrics and adjudication disagreement report as JSON."""
    out = output_path.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(asdict(report), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compute token-level & entity-level Cohen's kappa (Eq 3.1) and entity F1 "
            "between two annotators with adjudication report (E06-S5)."
        )
    )
    parser.add_argument("--annotator-a", type=Path, required=True)
    parser.add_argument("--annotator-b", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=DEFAULT_KAPPA_THRESHOLD)
    parser.add_argument("--report-out", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.notes.kappa``."""
    args = _build_parser().parse_args(argv)
    ann_a = load_annotations(args.annotator_a)
    ann_b = load_annotations(args.annotator_b)
    report = compute_agreement(ann_a, ann_b, threshold=args.threshold)

    if args.report_out is not None:
        write_disagreement_report(report, args.report_out)

    print(
        f"Agreement across {report.n_notes_compared} notes ({report.n_tokens_compared} tokens): "
        f"token_kappa={report.token_kappa:.4f}, entity_kappa={report.entity_kappa:.4f}, "
        f"entity_f1={report.entity_f1:.4f}, "
        f"meets_threshold(>={report.threshold:.2f})={report.meets_threshold}."
    )
    if report.warning is not None:
        print(report.warning)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
