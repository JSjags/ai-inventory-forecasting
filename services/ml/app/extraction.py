"""Manifest-driven token-classification serving for ``POST /extract`` (E07-S4).

Implements thesis Section 3.6.2 and ``docs/api/openapi.ml.yaml``:
- Discovers the latest staged model manifest under ``MODELS_DIR/extract/<version>/manifest.json``
  (TR9, matching ``app/forecasting.py``).
- Raises ``ModelNotLoadedError`` when no model manifest is staged so ``POST /extract``
  returns HTTP ``503 Service Unavailable`` (enabling the Go API TC9 manual-fallback flow).
- Supports both:
  1. Real fine-tuned AfroXLMR weights (``backend: "hf_token_classification"``) via lazy
     offline ``torch`` / ``transformers`` loading (``local_files_only=True``, zero outbound
     network calls in production).
  2. Lightweight deterministic ``backend: "rule_test"`` manifests for fast offline
     integration and CI testing without 1 GB model weights.

Serving code in ``app/`` NEVER imports training or LLM code from ``pipelines/`` (NFR5).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from app.config import settings
from app.schemas import EntityType, ExtractRequest, ExtractResponse, Span

VALID_ENTITY_TYPES: frozenset[str] = frozenset({"ITEM", "QTY", "UNIT", "PRICE", "AMOUNT"})
DEFAULT_MAX_LENGTH = 128

_TOKEN_RE = re.compile(
    r"(?:₦|NGN|N)\s?\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*"
    r"|[^\sA-Za-z0-9]"
)
_CURRENCY_OR_K_RE = re.compile(
    r"^(?:(?:₦|NGN|N)\s?\d+(?:,\d{3})*(?:\.\d+)?k?|\d+(?:,\d{3})*(?:\.\d+)?k|\d{1,3}(?:,\d{3})+)$",
    flags=re.IGNORECASE,
)
_PLAIN_NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")
_PUNCT_RE = re.compile(r"^[^\w\s]+$")

_QTY_WORDS: frozenset[str] = frozenset(
    {
        "half",
        "quarter",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
    }
)
_UNIT_WORDS: frozenset[str] = frozenset(
    {
        "pack",
        "packs",
        "paks",
        "pkt",
        "carton",
        "cartons",
        "karton",
        "ctn",
        "bag",
        "bags",
        "crate",
        "crates",
        "sachet",
        "sachets",
        "satchet",
        "tin",
        "tins",
        "bottle",
        "bottles",
        "botles",
        "roll",
        "rolls",
        "keg",
        "kegs",
        "dozen",
        "dozens",
        "paint",
        "paints",
        "piece",
        "pieces",
        "pcs",
    }
)
_PRICE_AFTER_WORDS: frozenset[str] = frozenset({"each", "per"})
_MONEY_PRECEDING_WORDS: frozenset[str] = frozenset(
    {"at", "for", "na", "pay", "paid", "spend", "spent", "total", "@"}
)
_STOPWORDS: frozenset[str] = frozenset(
    {
        "i",
        "we",
        "don",
        "sell",
        "sold",
        "buy",
        "bought",
        "restock",
        "restocked",
        "collect",
        "collected",
        "customer",
        "supplier",
        "carry",
        "bring",
        "brought",
        "go",
        "market",
        "pay",
        "paid",
        "spend",
        "spent",
        "take",
        "of",
        "at",
        "for",
        "in",
        "on",
        "to",
        "with",
        "and",
        "plus",
        "each",
        "per",
        "all",
        "na",
        "am",
        "total",
        "just",
        "sharp",
        "today",
        "this",
        "morning",
        "yesterday",
        "naira",
        "one",
    }
)

ExtractorPredictFn = Callable[[str], list[Span]]


class ModelNotLoadedError(RuntimeError):
    """Raised when no extraction model manifest is staged under ``MODELS_DIR/extract/``."""


@dataclass(frozen=True, slots=True)
class LoadedExtractModel:
    """Cached extractor artifact loaded from ``MODELS_DIR/extract/<version>/``."""

    version: str
    backend: str
    model_dir: Path
    manifest_mtime_ns: int
    predict: ExtractorPredictFn


_CACHED_MODEL: LoadedExtractModel | None = None


def reset_extractor_cache() -> None:
    """Clear the cached extractor instance (useful for tests switching ``MODELS_DIR``)."""
    global _CACHED_MODEL
    _CACHED_MODEL = None


def resolve_models_dir(models_dir: Path | str | None = None) -> Path:
    """Resolve the model artifact root from explicit argument, ``MODELS_DIR``, or config."""
    if models_dir is not None:
        return Path(models_dir).expanduser()
    env_override = os.environ.get("MODELS_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    return Path(settings.models_dir).expanduser()


def discover_extract_manifest(
    models_dir: Path | str | None = None,
) -> tuple[Path, dict[str, Any]] | None:
    """Discover the latest ``manifest.json`` under ``<models_dir>/extract/`` (TR9).

    Returns ``(version_dir, manifest_dict)`` or ``None`` when no extractor is staged.
    """
    extract_root = resolve_models_dir(models_dir) / "extract"
    if not extract_root.is_dir():
        return None

    candidates = sorted(
        (p for p in extract_root.iterdir() if p.is_dir() and (p / "manifest.json").is_file()),
        key=lambda p: p.name,
    )
    if not candidates:
        return None

    version_dir = candidates[-1]
    manifest_path = version_dir / "manifest.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return None
    return version_dir, raw


def get_loaded_extract_model_version(models_dir: Path | str | None = None) -> str | None:
    """Return the version string from a staged extract manifest, or ``None`` if unstaged."""
    discovered = discover_extract_manifest(models_dir)
    if discovered is None:
        return None
    _, manifest = discovered
    version = manifest.get("version")
    return str(version) if isinstance(version, str) and version.strip() else None


def _as_entity_type(raw_label: str) -> EntityType | None:
    upper = raw_label.strip().upper()
    if upper in VALID_ENTITY_TYPES:
        return cast(Literal["ITEM", "QTY", "UNIT", "PRICE", "AMOUNT"], upper)
    return None


def _bio_chunks_to_spans(
    text: str,
    token_offsets: list[tuple[int, int]],
    tags: list[str],
) -> list[Span]:
    """Convert BIO tags and exact token character offsets into ``Span`` objects."""
    spans: list[Span] = []
    cur_type: EntityType | None = None
    cur_start_tok = 0

    def _flush(end_tok: int) -> None:
        nonlocal cur_type
        if cur_type is None:
            return
        c_start = token_offsets[cur_start_tok][0]
        c_end = token_offsets[end_tok - 1][1]
        if 0 <= c_start < c_end <= len(text):
            spans.append(Span(type=cur_type, text=text[c_start:c_end], start=c_start, end=c_end))
        cur_type = None

    for idx, tag in enumerate(tags):
        if tag.startswith("B-"):
            _flush(idx)
            cur_type = _as_entity_type(tag[2:])
            cur_start_tok = idx
        elif tag.startswith("I-"):
            ent = _as_entity_type(tag[2:])
            if cur_type != ent:
                _flush(idx)
                cur_type = ent
                cur_start_tok = idx
        else:
            _flush(idx)

    _flush(len(tags))
    return spans


def _rule_test_extract(text: str) -> list[Span]:
    """Deterministic lightweight extractor for ``backend: "rule_test"`` CI/integration manifests.

    Produces exact character offsets over ``ITEM``, ``QTY``, ``UNIT``, ``PRICE``,
    and ``AMOUNT`` without requiring 1 GB AfroXLMR weights.
    """
    matches = list(_TOKEN_RE.finditer(text))
    if not matches:
        return []

    tokens = [m.group(0) for m in matches]
    lowers = [tok.lower() for tok in tokens]
    offsets = [(m.start(), m.end()) for m in matches]
    tags = ["O"] * len(tokens)
    n = len(tokens)

    # Pass 1: label money (PRICE vs AMOUNT), QTY, and UNIT.
    idx = 0
    while idx < n:
        tok = tokens[idx]
        low = lowers[idx]
        prev_low = lowers[idx - 1] if idx > 0 else ""
        next_low = lowers[idx + 1] if idx + 1 < n else ""
        next2_low = lowers[idx + 2] if idx + 2 < n else ""

        is_currency_like = bool(_CURRENCY_OR_K_RE.match(tok))
        is_plain_num = bool(_PLAIN_NUMBER_RE.match(tok))
        num_val = float(tok) if is_plain_num else -1.0

        # Handle "<number> naira" as a single PRICE or AMOUNT span.
        has_naira_suffix = (is_currency_like or is_plain_num) and next_low == "naira"
        after_money_tok = next2_low if has_naira_suffix else next_low

        is_price_context = after_money_tok in _PRICE_AFTER_WORDS or (
            idx >= 2 and lowers[idx - 2] == "one" and prev_low == "na"
        )
        is_money_context = (
            is_currency_like
            or has_naira_suffix
            or is_price_context
            or (is_plain_num and (num_val >= 50.0 or prev_low in _MONEY_PRECEDING_WORDS))
        )

        if is_money_context and (is_currency_like or is_plain_num):
            ent = "PRICE" if is_price_context else "AMOUNT"
            tags[idx] = f"B-{ent}"
            if has_naira_suffix:
                tags[idx + 1] = f"I-{ent}"
                idx += 2
                continue
            idx += 1
            continue

        # Quantities: small plain numbers or quantity words (e.g. "4", "half", "two").
        if (is_plain_num and num_val < 50.0) or (
            low in _QTY_WORDS and (low != "one" or next_low in _UNIT_WORDS)
        ):
            tags[idx] = "B-QTY"
            idx += 1
            continue

        # Standard retail units.
        if low in _UNIT_WORDS:
            tags[idx] = "B-UNIT"
            idx += 1
            continue

        idx += 1

    # Pass 2: label remaining contiguous product/expense word tokens as ITEM.
    for i in range(n):
        if tags[i] != "O":
            continue
        tok = tokens[i]
        low = lowers[i]
        if _PUNCT_RE.match(tok) or low in _STOPWORDS:
            continue
        tags[i] = "I-ITEM" if i > 0 and tags[i - 1] in {"B-ITEM", "I-ITEM"} else "B-ITEM"

    return _bio_chunks_to_spans(text, offsets, tags)


def _load_hf_extractor(version_dir: Path, manifest: Mapping[str, Any]) -> ExtractorPredictFn:
    """Lazily load a local HuggingFace AfroXLMR token-classification checkpoint (offline)."""
    try:
        import torch  # type: ignore[import-not-found]
        from transformers import (  # type: ignore[import-not-found]
            AutoModelForTokenClassification,
            AutoTokenizer,
        )
    except ImportError as exc:
        msg = (
            "AfroXLMR serving requires torch and transformers "
            "(`cd services/ml && uv sync --extra nlp`)."
        )
        raise ModelNotLoadedError(msg) from exc

    max_length = int(manifest.get("max_length", DEFAULT_MAX_LENGTH))
    tokenizer = AutoTokenizer.from_pretrained(str(version_dir), local_files_only=True)
    model = AutoModelForTokenClassification.from_pretrained(str(version_dir), local_files_only=True)
    model.eval()

    labels_file = version_dir / str(manifest.get("labels_file", "labels.json"))
    id2label: dict[int, str]
    if labels_file.is_file():
        labels_data = json.loads(labels_file.read_text(encoding="utf-8"))
        raw_id2label = labels_data.get("id2label", {})
        id2label = {int(k): str(v) for k, v in raw_id2label.items()}
    else:
        id2label = {int(k): str(v) for k, v in model.config.id2label.items()}

    def _predict(text: str) -> list[Span]:
        encoded = tokenizer(
            text,
            return_offsets_mapping=True,
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )
        offsets_tensor = encoded.pop("offset_mapping")[0].tolist()
        word_ids = encoded.word_ids(batch_index=0) if hasattr(encoded, "word_ids") else None

        with torch.no_grad():
            logits = model(**encoded).logits[0]
            pred_ids = logits.argmax(dim=-1).cpu().tolist()

        # Group sub-words into word-level offsets using first-sub-word labelling (thesis 3.6.2).
        word_offsets: list[tuple[int, int]] = []
        word_tags: list[str] = []
        prev_wid: int | None = None

        for idx, (offset_pair, pred_id) in enumerate(zip(offsets_tensor, pred_ids, strict=True)):
            c_start, c_end = int(offset_pair[0]), int(offset_pair[1])
            if c_start == c_end:
                prev_wid = None
                continue
            wid = word_ids[idx] if word_ids is not None else idx
            if wid is not None and wid == prev_wid and word_offsets:
                old_start, _ = word_offsets[-1]
                word_offsets[-1] = (old_start, max(word_offsets[-1][1], c_end))
            else:
                word_offsets.append((c_start, c_end))
                word_tags.append(id2label.get(int(pred_id), "O"))
            prev_wid = wid

        return _bio_chunks_to_spans(text, word_offsets, word_tags)

    return _predict


def load_extractor(models_dir: Path | str | None = None) -> LoadedExtractModel:
    """Load (or return cached) extractor from ``MODELS_DIR/extract/<version>/manifest.json``."""
    global _CACHED_MODEL

    discovered = discover_extract_manifest(models_dir)
    if discovered is None:
        _CACHED_MODEL = None
        raise ModelNotLoadedError("extraction model not loaded")

    version_dir, manifest = discovered
    resolved_dir = version_dir.resolve()
    manifest_mtime_ns = (version_dir / "manifest.json").stat().st_mtime_ns

    if (
        _CACHED_MODEL is not None
        and _CACHED_MODEL.model_dir == resolved_dir
        and _CACHED_MODEL.manifest_mtime_ns == manifest_mtime_ns
    ):
        return _CACHED_MODEL

    version = str(manifest.get("version") or version_dir.name).strip()
    if not version:
        raise ModelNotLoadedError("extraction model not loaded")

    backend = str(manifest.get("backend") or "hf_token_classification").strip().lower()
    if backend == "rule_test":
        predict_fn: ExtractorPredictFn = _rule_test_extract
    elif backend in {"hf_token_classification", "afroxlmr"}:
        predict_fn = _load_hf_extractor(resolved_dir, manifest)
    else:
        msg = f"Unsupported extraction manifest backend: {backend!r}"
        raise ModelNotLoadedError(msg)

    loaded = LoadedExtractModel(
        version=version,
        backend=backend,
        model_dir=resolved_dir,
        manifest_mtime_ns=manifest_mtime_ns,
        predict=predict_fn,
    )
    _CACHED_MODEL = loaded
    return loaded


def warmup_extractor(models_dir: Path | str | None = None) -> str | None:
    """Attempt to load any staged extractor at service startup without failing if unstaged."""
    try:
        return load_extractor(models_dir).version
    except ModelNotLoadedError:
        return None


def extract_note(
    payload: ExtractRequest,
    *,
    models_dir: Path | str | None = None,
) -> ExtractResponse:
    """Run staged token classification on ``payload.text`` and return ``ExtractResponse``."""
    model = load_extractor(models_dir)
    spans = model.predict(payload.text)
    return ExtractResponse(spans=spans, model_version=model.version)
