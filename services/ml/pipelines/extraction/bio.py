"""Shared BIO label schema, span/BIO alignment, and exact entity-level scoring.

Implements the thesis Section 3.5.5 (Table 3.10) BIO tagging scheme and
Section 3.7.2 (Equations 3.4-3.6) exact-match entity-level precision, recall,
and F1 scoring over the five retail-note entity types:
``ITEM``, ``QTY``, ``UNIT``, ``PRICE``, and ``AMOUNT``.

``seqeval`` is imported lazily when installed so base unit tests and offline
environments run without optional NLP extras while producing identical
exact-type, exact-boundary scores.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

ENTITY_TYPES: tuple[str, ...] = ("ITEM", "QTY", "UNIT", "PRICE", "AMOUNT")

# Exact 11-label schema from thesis Table 3.10 (BIO tagging, five entity types).
BIO_LABELS: list[str] = [
    "O",
    "B-ITEM",
    "I-ITEM",
    "B-QTY",
    "I-QTY",
    "B-UNIT",
    "I-UNIT",
    "B-PRICE",
    "I-PRICE",
    "B-AMOUNT",
    "I-AMOUNT",
]

LABEL2ID: dict[str, int] = {label: idx for idx, label in enumerate(BIO_LABELS)}
ID2LABEL: dict[int, str] = {idx: label for idx, label in enumerate(BIO_LABELS)}
VALID_BIO_TAGS: frozenset[str] = frozenset(BIO_LABELS)

# Strict project language scope (thesis Section 1.5, docs/MULTILINGUAL.md §1).
ALLOWED_LANGUAGES: tuple[str, ...] = ("en", "pcm", "mixed")

# Deterministic tokenizer consistent with pipelines/notes/generate_synthetic.py:
# preserves currency-prefixed figures (₦10,000, N15,000, ₦2.5k), comma/decimal/k
# shorthand (2,500, 2.5k), words (including hyphenated/apostrophe), and punctuation.
TOKEN_PATTERN = re.compile(
    r"(?:₦|NGN|N)\s?\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|[A-Za-z]+(?:[-'][A-Za-z]+)*"
    r"|[^\sA-Za-z0-9]"
)


def tokenize_with_offsets(text: str) -> tuple[list[str], list[tuple[int, int]]]:
    """Tokenize ``text`` deterministically into ``(tokens, [(start, end), ...])``."""
    tokens: list[str] = []
    offsets: list[tuple[int, int]] = []
    for match in TOKEN_PATTERN.finditer(text):
        tokens.append(match.group(0))
        offsets.append((match.start(), match.end()))
    return tokens, offsets


def align_tokens_to_text(text: str, tokens: Sequence[str]) -> list[tuple[int, int]]:
    """Recover exact half-open ``(start, end)`` character offsets for ``tokens`` in ``text``."""
    offsets: list[tuple[int, int]] = []
    cursor = 0
    for idx, token in enumerate(tokens):
        if not token:
            msg = f"Empty token at index {idx} cannot be aligned to text."
            raise ValueError(msg)
        pos = text.find(token, cursor)
        if pos == -1:
            msg = f"Token {token!r} (index {idx}) not found in text from char offset {cursor}."
            raise ValueError(msg)
        end = pos + len(token)
        offsets.append((pos, end))
        cursor = end
    return offsets


def _normalize_span_fields(span: Mapping[str, Any] | Any) -> tuple[str, int, int]:
    """Extract ``(entity_type, start, end)`` from a dict-like or attribute-bearing span."""
    if isinstance(span, Mapping):
        raw_type = span.get("type") if "type" in span else span.get("label")
        start = int(span["start"])
        end = int(span["end"])
    else:
        raw_type = getattr(span, "type", getattr(span, "label", None))
        start = int(span.start)
        end = int(span.end)

    ent_type = str(raw_type or "").strip().upper()
    if ent_type not in ENTITY_TYPES:
        msg = f"Unsupported entity type {raw_type!r}. Allowed: {ENTITY_TYPES}."
        raise ValueError(msg)
    if start < 0 or end <= start:
        msg = f"Invalid character span offsets: start={start}, end={end}."
        raise ValueError(msg)
    return ent_type, start, end


def spans_to_bio_tags(
    text: str,
    tokens: Sequence[str],
    spans: Sequence[Mapping[str, Any] | Any],
    *,
    token_offsets: Sequence[tuple[int, int]] | None = None,
) -> list[str]:
    """Convert character-level entity spans into BIO tags aligned with ``tokens``.

    Implements thesis Section 3.5.5 (Table 3.10): the first token overlapping a
    span receives ``B-<TYPE>``, subsequent tokens receive ``I-<TYPE>``, and all
    other tokens receive ``O``.
    """
    if not tokens:
        return []

    offsets = (
        list(token_offsets) if token_offsets is not None else align_tokens_to_text(text, tokens)
    )
    if len(offsets) != len(tokens):
        msg = f"token_offsets length ({len(offsets)}) must match tokens length ({len(tokens)})."
        raise ValueError(msg)

    tags = ["O"] * len(tokens)
    normalized: list[tuple[int, int, str]] = []
    for span in spans:
        ent_type, start, end = _normalize_span_fields(span)
        if end > len(text):
            msg = f"Span end ({end}) exceeds text length ({len(text)})."
            raise ValueError(msg)
        normalized.append((start, end, ent_type))

    # Apply spans in deterministic left-to-right order without overwriting earlier spans.
    normalized.sort(key=lambda item: (item[0], item[1]))
    for start, end, ent_type in normalized:
        matched = [
            idx
            for idx, (tok_start, tok_end) in enumerate(offsets)
            if tok_end > start and tok_start < end and tags[idx] == "O"
        ]
        for pos, tok_idx in enumerate(matched):
            tags[tok_idx] = f"B-{ent_type}" if pos == 0 else f"I-{ent_type}"

    return tags


def bio_tags_to_spans(
    text: str,
    tokens: Sequence[str],
    tags: Sequence[str],
    *,
    token_offsets: Sequence[tuple[int, int]] | None = None,
) -> list[dict[str, Any]]:
    """Recover exact character-offset entity spans from ``(text, tokens, tags)``.

    Follows IOB2 / ``seqeval`` chunking rules:
    - ``B-<TYPE>`` starts a new entity span of ``<TYPE>``.
    - ``I-<TYPE>`` continues an active ``<TYPE>`` span, or starts a new ``<TYPE>``
      span if preceded by ``O`` or a different entity type.
    - ``O`` closes any active span.

    Returns dicts matching the API ``Span`` contract: ``{"type", "text", "start", "end"}``.
    """
    if len(tokens) != len(tags):
        msg = f"tokens length ({len(tokens)}) must match tags length ({len(tags)})."
        raise ValueError(msg)
    if not tokens:
        return []

    offsets = (
        list(token_offsets) if token_offsets is not None else align_tokens_to_text(text, tokens)
    )
    if len(offsets) != len(tokens):
        msg = f"token_offsets length ({len(offsets)}) must match tokens length ({len(tokens)})."
        raise ValueError(msg)

    for tag in tags:
        if tag not in VALID_BIO_TAGS:
            msg = f"Invalid BIO tag {tag!r}. Allowed: {BIO_LABELS}."
            raise ValueError(msg)

    chunks = extract_bio_chunks(tags)
    spans: list[dict[str, Any]] = []
    for ent_type, start_tok, end_tok in chunks:
        char_start = offsets[start_tok][0]
        char_end = offsets[end_tok - 1][1]
        spans.append(
            {
                "type": ent_type,
                "text": text[char_start:char_end],
                "start": char_start,
                "end": char_end,
            }
        )
    return spans


def locate_text_spans(
    text: str,
    raw_spans: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Locate structured entity strings (e.g. from an LLM JSON response) in ``text``.

    Preserves exact character offsets when valid ``start``/``end`` are already
    present; otherwise searches ``text`` left-to-right without reusing character
    ranges already claimed by earlier entities, falling back to case-insensitive
    matching if needed.
    """
    used_ranges: list[tuple[int, int]] = []
    located: list[dict[str, Any]] = []
    lower_text = text.lower()

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= u_start or start >= u_end) for u_start, u_end in used_ranges)

    for raw in raw_spans:
        raw_type = raw.get("type") if "type" in raw else raw.get("label")
        ent_type = str(raw_type or "").strip().upper()
        if ent_type not in ENTITY_TYPES:
            continue

        span_text = str(raw.get("text", "")).strip()
        if not span_text:
            continue

        # Fast path: valid character offsets already provided and match text.
        if "start" in raw and "end" in raw and raw["start"] is not None and raw["end"] is not None:
            start_i = int(raw["start"])
            end_i = int(raw["end"])
            if (
                0 <= start_i < end_i <= len(text)
                and text[start_i:end_i].lower() == span_text.lower()
                and not _overlaps(start_i, end_i)
            ):
                used_ranges.append((start_i, end_i))
                located.append(
                    {
                        "type": ent_type,
                        "text": text[start_i:end_i],
                        "start": start_i,
                        "end": end_i,
                    }
                )
                continue

        # Exact-case search first, then case-insensitive fallback.
        found_range: tuple[int, int] | None = None
        for haystack, needle in ((text, span_text), (lower_text, span_text.lower())):
            search_from = 0
            while search_from <= len(haystack) - len(needle):
                pos = haystack.find(needle, search_from)
                if pos == -1:
                    break
                end_pos = pos + len(needle)
                if not _overlaps(pos, end_pos):
                    found_range = (pos, end_pos)
                    break
                search_from = pos + 1
            if found_range is not None:
                break

        if found_range is not None:
            start_pos, end_pos = found_range
            used_ranges.append((start_pos, end_pos))
            located.append(
                {
                    "type": ent_type,
                    "text": text[start_pos:end_pos],
                    "start": start_pos,
                    "end": end_pos,
                }
            )

    located.sort(key=lambda item: (int(item["start"]), int(item["end"])))
    return located


def extract_bio_chunks(tags: Sequence[str]) -> list[tuple[str, int, int]]:
    """Extract ``(entity_type, start_tok, end_tok)`` chunks using IOB2 / ``seqeval`` rules."""
    chunks: list[tuple[str, int, int]] = []
    cur_type: str | None = None
    cur_start = 0

    for idx, tag in enumerate(tags):
        if tag.startswith("B-"):
            if cur_type is not None:
                chunks.append((cur_type, cur_start, idx))
            cur_type = tag[2:]
            cur_start = idx
        elif tag.startswith("I-"):
            ent_type = tag[2:]
            if cur_type != ent_type:
                if cur_type is not None:
                    chunks.append((cur_type, cur_start, idx))
                cur_type = ent_type
                cur_start = idx
        else:
            if cur_type is not None:
                chunks.append((cur_type, cur_start, idx))
                cur_type = None

    if cur_type is not None:
        chunks.append((cur_type, cur_start, len(tags)))
    return chunks


def _prf_from_counts(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    """Compute exact entity precision (Eq 3.4), recall (Eq 3.5), and F1 (Eq 3.6)."""
    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (
        float((2.0 * precision * recall) / (precision + recall))
        if (precision + recall) > 0.0
        else 0.0
    )
    return precision, recall, f1


def exact_entity_f1(
    y_true: Sequence[Sequence[str]],
    y_pred: Sequence[Sequence[str]],
    *,
    use_seqeval: bool = True,
) -> dict[str, Any]:
    """Compute exact-match entity-level micro P/R/F1 and per-entity breakdown.

    Implements thesis Equations 3.4 (precision), 3.5 (recall), and 3.6 (F1) with
    exact entity-type and exact boundary matching (``seqeval`` IOB2 semantics).
    Delegates micro P/R/F1 verification to ``seqeval`` when installed and
    ``use_seqeval=True``; otherwise uses the identical pure-Python computation.
    """
    if len(y_true) != len(y_pred):
        msg = f"y_true ({len(y_true)}) and y_pred ({len(y_pred)}) must have the same length."
        raise ValueError(msg)

    tp_total = 0
    fp_total = 0
    fn_total = 0
    tp_by_type: Counter[str] = Counter()
    fp_by_type: Counter[str] = Counter()
    fn_by_type: Counter[str] = Counter()

    true_lists: list[list[str]] = []
    pred_lists: list[list[str]] = []

    for seq_idx, (true_seq, pred_seq) in enumerate(zip(y_true, y_pred, strict=True)):
        if len(true_seq) != len(pred_seq):
            msg = (
                f"Sequence {seq_idx} length mismatch: "
                f"len(y_true)={len(true_seq)} != len(y_pred)={len(pred_seq)}."
            )
            raise ValueError(msg)
        t_list = list(true_seq)
        p_list = list(pred_seq)
        true_lists.append(t_list)
        pred_lists.append(p_list)

        true_chunks = set(extract_bio_chunks(t_list))
        pred_chunks = set(extract_bio_chunks(p_list))

        matched = true_chunks & pred_chunks
        false_pos = pred_chunks - true_chunks
        false_neg = true_chunks - pred_chunks

        tp_total += len(matched)
        fp_total += len(false_pos)
        fn_total += len(false_neg)

        for ent_type, _, _ in matched:
            tp_by_type[ent_type] += 1
        for ent_type, _, _ in false_pos:
            fp_by_type[ent_type] += 1
        for ent_type, _, _ in false_neg:
            fn_by_type[ent_type] += 1

    precision, recall, f1 = _prf_from_counts(tp_total, fp_total, fn_total)
    scorer_backend = "pure_python"

    if use_seqeval and true_lists:
        try:
            from seqeval.metrics import (  # type: ignore[import-not-found]
                f1_score as seqeval_f1,
            )
            from seqeval.metrics import (
                precision_score as seqeval_precision,
            )
            from seqeval.metrics import (
                recall_score as seqeval_recall,
            )

            precision = float(seqeval_precision(true_lists, pred_lists, zero_division=0))
            recall = float(seqeval_recall(true_lists, pred_lists, zero_division=0))
            f1 = float(seqeval_f1(true_lists, pred_lists, zero_division=0))
            scorer_backend = "seqeval"
        except ImportError:
            pass

    per_entity: dict[str, dict[str, float | int]] = {}
    all_types = list(ENTITY_TYPES) + sorted(
        (set(tp_by_type) | set(fp_by_type) | set(fn_by_type)) - set(ENTITY_TYPES)
    )
    for ent_type in all_types:
        tp_e = tp_by_type[ent_type]
        fp_e = fp_by_type[ent_type]
        fn_e = fn_by_type[ent_type]
        p_e, r_e, f1_e = _prf_from_counts(tp_e, fp_e, fn_e)
        per_entity[ent_type] = {
            "precision": p_e,
            "recall": r_e,
            "f1": f1_e,
            "support": tp_e + fn_e,
            "tp": tp_e,
            "fp": fp_e,
            "fn": fn_e,
        }

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "support": tp_total + fn_total,
        "tp": tp_total,
        "fp": fp_total,
        "fn": fn_total,
        "per_entity": per_entity,
        "scorer": scorer_backend,
    }
