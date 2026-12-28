"""Seeded synthetic retail note generator for English, Nigerian Pidgin, and Mixed notes.

Implements E06-S3 (thesis Section 3.5.5, ``docs/MULTILINGUAL.md`` §1 & §3,
``contracts/assumptions.yaml`` A1 & A9):
- Generates realistic Nigerian provision-shop notes strictly within the
  approved language scope: **English (40%)**, **Nigerian Pidgin (40%)**, and
  **Mixed English/Pidgin (20%)**. Zero Yoruba, Hausa, Igbo, voice, or WhatsApp.
- Covers sales, purchases, expenses, multi-item notes, diverse number/currency
  formats (``2500``, ``2,500``, ``2.5k``, ``₦10k``, ``N15,000``, ``half``,
  ``two thousand five hundred``), common Lagos/Nigerian market goods, units,
  and informal spelling/typo variants.
- Produces exact character-level token offsets, entity spans, and valid BIO
  tags over ``{O, B-/I-{ITEM, QTY, UNIT, PRICE, AMOUNT}}`` plus stable
  ``template_id`` for group-safe splitting in ``split_dataset.py``.

Run as ``python -m pipelines.notes.generate_synthetic --count 250 --output /tmp/synthetic.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SEED = 42  # Assumption A9 (contracts/assumptions.yaml)
DEFAULT_COUNT = 250

ALLOWED_LANGUAGES: tuple[str, ...] = ("en", "pcm", "mixed")
DEFAULT_LANGUAGE_RATIOS: dict[str, float] = {
    "en": 0.40,
    "pcm": 0.40,
    "mixed": 0.20,
}

ENTITY_TYPES: tuple[str, ...] = ("ITEM", "QTY", "UNIT", "PRICE", "AMOUNT")
VALID_BIO_TAGS: frozenset[str] = frozenset(
    {"O", *(f"{prefix}-{ent}" for ent in ENTITY_TYPES for prefix in ("B", "I"))}
)

# Tokenizer keeps currency-prefixed numbers (₦10,000, N15,000, ₦2.5k), comma/decimal/k numbers
# (2,500, 2.5k, 1.5), words (including hyphenated), and standalone punctuation as clean tokens.
TOKEN_PATTERN = re.compile(
    r"(?:₦|NGN|N)\s?\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|\d+(?:,\d{3})*(?:\.\d+)?k?"
    r"|[A-Za-z]+(?:[-'][A-Za-z]+)*"
    r"|[^\sA-Za-z0-9]"
)


@dataclass(frozen=True, slots=True)
class ProductSpec:
    """Catalog entry for common Nigerian provision-shop goods."""

    names: tuple[str, ...]
    units: tuple[str, ...]
    unit_price_min: int
    unit_price_max: int
    step: int


PRODUCT_CATALOG: tuple[ProductSpec, ...] = (
    ProductSpec(
        ("Peak milk", "Peak milk 400g", "Peak evaporated milk"),
        ("tin", "pack", "carton"),
        900,
        30000,
        100,
    ),
    ProductSpec(
        ("Indomie", "Indomie Super Pack", "Indomie 70g", "Indomi noodles"),
        ("carton", "pack", "sachet"),
        400,
        15000,
        100,
    ),
    ProductSpec(
        ("Golden Penny garri", "Golden Penny garri 1kg", "garri"),
        ("bag", "pack", "paint"),
        1200,
        45000,
        100,
    ),
    ProductSpec(
        ("Golden Penny semovita", "Semovita 2kg", "semovita"),
        ("bag", "pack", "carton"),
        2500,
        24000,
        100,
    ),
    ProductSpec(
        ("Milo", "Milo 400g", "Milo refill"), ("tin", "sachet", "carton", "pack"), 500, 28000, 100
    ),
    ProductSpec(
        ("Dangote sugar", "Dangote sugar 500g", "Dangote suger"),
        ("pack", "bag", "sachet"),
        800,
        52000,
        100,
    ),
    ProductSpec(
        ("Power Oil", "Power Oil 5L", "Power Oil 750ml"),
        ("bottle", "keg", "sachet", "carton"),
        1500,
        36000,
        100,
    ),
    ProductSpec(("Gala", "Gala sausage roll"), ("pack", "carton", "roll"), 200, 9500, 50),
    ProductSpec(("Malta Guinness", "Malta Guiness"), ("crate", "pack", "bottle"), 600, 14500, 100),
    ProductSpec(
        ("Coca-Cola", "Coke 50cl", "Coca Cola"), ("crate", "pack", "bottle"), 400, 8500, 50
    ),
    ProductSpec(("Pure Water", "Sachet water"), ("bag", "pack"), 300, 500, 50),
    ProductSpec(("Bournvita", "Bournvita 500g"), ("tin", "sachet", "carton"), 1500, 26000, 100),
    ProductSpec(("Titus sardine", "Titus sardines"), ("tin", "carton", "pack"), 1200, 48000, 100),
    ProductSpec(("Gino tomato paste", "Gino tomato"), ("sachet", "roll", "carton"), 250, 16000, 50),
    ProductSpec(
        ("Omo detergent", "Omo washing powder"), ("sachet", "pack", "carton"), 300, 12000, 50
    ),
    ProductSpec(
        ("Hypo bleach", "Hypo sachet"), ("sachet", "bottle", "pack", "carton"), 200, 9000, 50
    ),
    ProductSpec(("Close-Up toothpaste", "Close Up"), ("pack", "dozen", "carton"), 900, 15000, 100),
    ProductSpec(
        ("Three Crowns milk", "Three Crowns 160g"), ("tin", "pack", "carton"), 800, 27000, 100
    ),
    ProductSpec(
        ("Honeywell noodles", "Honeywell Super Pack"), ("carton", "pack"), 4000, 13500, 100
    ),
    ProductSpec(
        ("Mamador oil", "Mamador cooking oil 2.5L"), ("bottle", "keg", "carton"), 3500, 34000, 100
    ),
    ProductSpec(
        ("Dettol soap", "Dettol antiseptic soap"), ("pack", "dozen", "carton"), 1100, 18000, 100
    ),
    ProductSpec(("Cabin biscuit", "Cabin biscut"), ("pack", "carton"), 1200, 14000, 100),
)

EXPENSE_ITEMS: tuple[tuple[str, int, int], ...] = (
    ("gen fuel", 2500, 15000),
    ("shop transport", 1000, 6000),
    ("NEPA light bill", 3000, 20000),
    ("nylon bags", 1200, 5000),
    ("shop rent contribution", 10000, 50000),
    ("barrows offloading", 500, 3000),
    ("cleaning supplies", 1000, 4500),
    ("generator oil", 2000, 7500),
    ("POS charges", 500, 2500),
    ("market levy", 500, 2000),
)

UNIT_VARIANTS: dict[str, tuple[str, ...]] = {
    "carton": ("carton", "cartons", "karton", "ctn"),
    "pack": ("pack", "packs", "paks", "pkt"),
    "bag": ("bag", "bags"),
    "crate": ("crate", "crates"),
    "sachet": ("sachet", "sachets", "satchet"),
    "tin": ("tin", "tins"),
    "bottle": ("bottle", "bottles", "botles"),
    "roll": ("roll", "rolls"),
    "keg": ("keg", "kegs"),
    "dozen": ("dozen", "dozens"),
    "paint": ("paint", "paints"),
}

QTY_OPTIONS: tuple[tuple[str, float], ...] = (
    ("1", 1.0),
    ("2", 2.0),
    ("3", 3.0),
    ("4", 4.0),
    ("5", 5.0),
    ("6", 6.0),
    ("8", 8.0),
    ("10", 10.0),
    ("12", 12.0),
    ("half", 0.5),
    ("two", 2.0),
    ("three", 3.0),
    ("four", 4.0),
    ("five", 5.0),
    ("six", 6.0),
    ("1.5", 1.5),
)

WRITTEN_AMOUNTS: dict[int, str] = {
    500: "five hundred",
    1000: "one thousand",
    1500: "one thousand five hundred",
    2000: "two thousand",
    2500: "two thousand five hundred",
    3000: "three thousand",
    3500: "three thousand five hundred",
    4000: "four thousand",
    5000: "five thousand",
    7500: "seven thousand five hundred",
    10000: "ten thousand",
    12000: "twelve thousand",
    15000: "fifteen thousand",
    20000: "twenty thousand",
}


def resolve_seed(seed: int | None = None) -> int:
    """Resolve RNG seed from explicit arg, ``GLOBAL_SEED`` env var, or default 42 (A9)."""
    if seed is not None:
        return int(seed)
    raw = os.environ.get("GLOBAL_SEED", "").strip()
    return int(raw) if raw else DEFAULT_SEED


def _format_money(amount: int, rng: random.Random) -> str:
    """Format an integer NGN figure across realistic retail shorthand variants."""
    amount = max(100, int(amount))
    styles: list[str] = [
        f"{amount}",
        f"{amount:,}",
        f"₦{amount:,}",
        f"N{amount:,}",
        f"{amount:,} naira",
        f"{amount} naira",
    ]
    if amount >= 1000 and amount % 1000 == 0:
        k_val = amount // 1000
        styles.extend([f"{k_val}k", f"₦{k_val}k", f"N{k_val}k"])
    elif amount >= 1000 and amount % 500 == 0:
        k_str = f"{amount / 1000:.1f}"
        styles.extend([f"{k_str}k", f"₦{k_str}k"])
    if amount in WRITTEN_AMOUNTS:
        styles.append(WRITTEN_AMOUNTS[amount])
    return rng.choice(styles)


def _choose_unit_surface(base_unit: str, qty_num: float, rng: random.Random) -> str:
    """Select singular/plural or informal spelling variant for a unit."""
    variants = UNIT_VARIANTS.get(base_unit, (base_unit,))
    if qty_num <= 1.0:
        return base_unit
    return rng.choice(variants)


def tokenize_with_spans(text: str) -> tuple[list[str], list[list[int]]]:
    """Tokenize ``text`` deterministically and return ``(tokens, [[start, end], ...])``."""
    tokens: list[str] = []
    spans: list[list[int]] = []
    for match in TOKEN_PATTERN.finditer(text):
        tokens.append(match.group(0))
        spans.append([match.start(), match.end()])
    return tokens, spans


def build_bio_from_segments(
    segments: Sequence[tuple[str, str | None]],
) -> dict[str, Any]:
    """Assemble raw text, exact character entities, tokens, spans, and BIO tags from segments.

    Each segment is ``(fragment_text, entity_label_or_None)``. Adjacent non-empty
    segments are joined with single spaces unless the next fragment starts with
    punctuation (``,``, ``.``, ``;``).
    """
    parts: list[str] = []
    entity_char_spans: list[tuple[int, int, str]] = []
    cursor = 0

    for raw_frag, label in segments:
        frag = raw_frag.strip()
        if not frag:
            continue
        if parts and frag[0] not in {",", ".", ";", ":"}:
            parts.append(" ")
            cursor += 1
        start = cursor
        parts.append(frag)
        cursor += len(frag)
        if label is not None:
            if label not in ENTITY_TYPES:
                msg = f"Unsupported entity label: {label}"
                raise ValueError(msg)
            entity_char_spans.append((start, cursor, label))

    text = "".join(parts)
    tokens, token_spans = tokenize_with_spans(text)
    bio_tags = ["O"] * len(tokens)
    entities: list[dict[str, Any]] = []

    for ent_start, ent_end, label in entity_char_spans:
        matched_indices = [
            idx
            for idx, (t_start, t_end) in enumerate(token_spans)
            if t_start >= ent_start and t_end <= ent_end
        ]
        if not matched_indices:
            msg = f"Entity span ({ent_start}, {ent_end}, {label}) matched zero tokens in {text!r}"
            raise ValueError(msg)
        for pos, tok_idx in enumerate(matched_indices):
            bio_tags[tok_idx] = f"B-{label}" if pos == 0 else f"I-{label}"
        entities.append(
            {
                "start": ent_start,
                "end": ent_end,
                "label": label,
                "text": text[ent_start:ent_end],
            }
        )

    return {
        "text": text,
        "tokens": tokens,
        "token_spans": token_spans,
        "bio_tags": bio_tags,
        "entities": entities,
    }


def validate_bio_record(record: Mapping[str, Any]) -> None:
    """Assert structural, offset, language-scope, and BIO transition validity for one note."""
    lang = record.get("language")
    if lang not in ALLOWED_LANGUAGES:
        msg = f"Out-of-scope language '{lang}'. Allowed: {ALLOWED_LANGUAGES}"
        raise ValueError(msg)

    text = str(record["text"])
    tokens: list[str] = list(record["tokens"])
    spans: list[list[int]] = list(record["token_spans"])
    bio_tags: list[str] = list(record["bio_tags"])
    entities: list[dict[str, Any]] = list(record.get("entities", []))

    if not (len(tokens) == len(spans) == len(bio_tags)):
        msg = "Length mismatch across tokens, token_spans, and bio_tags."
        raise ValueError(msg)
    if not tokens:
        msg = "Record has zero tokens."
        raise ValueError(msg)

    prev_tag = "O"
    for tok, (start, end), tag in zip(tokens, spans, bio_tags, strict=True):
        if text[start:end] != tok:
            msg = f"Token span mismatch: text[{start}:{end}]={text[start:end]!r} != {tok!r}"
            raise ValueError(msg)
        if tag not in VALID_BIO_TAGS:
            msg = f"Invalid BIO tag: {tag!r}"
            raise ValueError(msg)
        if tag.startswith("I-"):
            ent = tag[2:]
            if prev_tag not in {f"B-{ent}", f"I-{ent}"}:
                msg = f"Orphan I- tag '{tag}' after '{prev_tag}' in {text!r}"
                raise ValueError(msg)
        prev_tag = tag

    for entity_item in entities:
        e_start = int(entity_item["start"])
        e_end = int(entity_item["end"])
        e_label = str(entity_item["label"])
        e_text = str(entity_item["text"])
        if e_label not in ENTITY_TYPES:
            msg = f"Invalid entity label: {e_label}"
            raise ValueError(msg)
        if text[e_start:e_end] != e_text:
            msg = f"Entity offset mismatch: text[{e_start}:{e_end}] != {e_text!r}"
            raise ValueError(msg)


def _sample_item_fields(rng: random.Random) -> dict[str, Any]:
    spec = rng.choice(PRODUCT_CATALOG)
    item_name = rng.choice(spec.names)
    qty_text, qty_num = rng.choice(QTY_OPTIONS)
    base_unit = rng.choice(spec.units)
    unit_text = _choose_unit_surface(base_unit, qty_num, rng)

    steps = max(1, (spec.unit_price_max - spec.unit_price_min) // spec.step)
    unit_price = spec.unit_price_min + rng.randint(0, steps) * spec.step
    total_amount = max(100, int(round(unit_price * qty_num / 50.0) * 50))
    return {
        "item": item_name,
        "qty": qty_text,
        "unit": unit_text,
        "price_str": _format_money(unit_price, rng),
        "amount_str": _format_money(total_amount, rng),
    }


def _generate_one_note(
    *,
    language: str,
    note_index: int,
    rng: random.Random,
) -> dict[str, Any]:
    """Render one synthetic note with exact BIO tags and template_id."""
    f1 = _sample_item_fields(rng)
    f2 = _sample_item_fields(rng)
    while f2["item"] == f1["item"]:
        f2 = _sample_item_fields(rng)
    exp_item, exp_min, exp_max = rng.choice(EXPENSE_ITEMS)
    exp_amt = _format_money(rng.randrange(exp_min, exp_max + 1, 100), rng)

    # Each template tuple: (template_id, note_type, list_of_(text, label | None))
    en_templates: list[tuple[str, str, list[tuple[str, str | None]]]] = [
        (
            "en_sale_at_amount",
            "sale",
            [
                ("Sold", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                ("of", None),
                (f1["item"], "ITEM"),
                ("at", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "en_sale_unit_price_each",
            "sale",
            [
                ("Sold", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                (",", None),
                (f1["price_str"], "PRICE"),
                ("each", None),
            ],
        ),
        (
            "en_sale_item_first",
            "sale",
            [
                (f1["item"], "ITEM"),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                ("sold for", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "en_sale_price_and_total",
            "sale",
            [
                ("Customer bought", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("at", None),
                (f1["price_str"], "PRICE"),
                ("each, total", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "en_purchase_for_amount",
            "purchase",
            [
                ("Restocked", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                ("of", None),
                (f1["item"], "ITEM"),
                ("for", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "en_purchase_per_unit",
            "purchase",
            [
                ("Bought", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("@", None),
                (f1["price_str"], "PRICE"),
                ("per", None),
                (f1["unit"], "UNIT"),
            ],
        ),
        (
            "en_multi_item_sale",
            "sale",
            [
                ("Sold", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("for", None),
                (f1["amount_str"], "AMOUNT"),
                ("and", None),
                (f2["qty"], "QTY"),
                (f2["unit"], "UNIT"),
                (f2["item"], "ITEM"),
                ("at", None),
                (f2["price_str"], "PRICE"),
                ("each", None),
            ],
        ),
        (
            "en_expense_basic",
            "expense",
            [
                ("Paid", None),
                (exp_amt, "AMOUNT"),
                ("for", None),
                (exp_item, "ITEM"),
                ("today", None),
            ],
        ),
    ]

    pcm_templates: list[tuple[str, str, list[tuple[str, str | None]]]] = [
        (
            "pcm_don_sell_each",
            "sale",
            [
                ("I don sell", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                (",", None),
                (f1["price_str"], "PRICE"),
                ("each", None),
            ],
        ),
        (
            "pcm_customer_carry_total",
            "sale",
            [
                ("Customer carry", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("for", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "pcm_sell_na_amount",
            "sale",
            [
                ("I sell", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("all na", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "pcm_buy_market_total",
            "purchase",
            [
                ("I go market buy", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("pay", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "pcm_collect_supplier_price",
            "purchase",
            [
                ("I collect", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("one na", None),
                (f1["price_str"], "PRICE"),
            ],
        ),
        (
            "pcm_multi_item_plus",
            "sale",
            [
                ("I don sell", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                (f1["amount_str"], "AMOUNT"),
                ("plus", None),
                (f2["qty"], "QTY"),
                (f2["unit"], "UNIT"),
                (f2["item"], "ITEM"),
                (f2["price_str"], "PRICE"),
                ("each", None),
            ],
        ),
        (
            "pcm_item_first_na",
            "sale",
            [
                (f1["item"], "ITEM"),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                ("we sell am", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "pcm_expense_spend",
            "expense",
            [("I spend", None), (exp_amt, "AMOUNT"), ("take buy", None), (exp_item, "ITEM")],
        ),
    ]

    mixed_templates: list[tuple[str, str, list[tuple[str, str | None]]]] = [
        (
            "mixed_don_supply_price",
            "purchase",
            [
                ("Supplier don bring", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                ("of", None),
                (f1["item"], "ITEM"),
                ("at", None),
                (f1["price_str"], "PRICE"),
                ("per", None),
                (f1["unit"], "UNIT"),
            ],
        ),
        (
            "mixed_sell_quick_total",
            "sale",
            [
                ("Just sell", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("total na", None),
                (f1["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "mixed_restock_dey_pay",
            "purchase",
            [
                ("We restock", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("and pay", None),
                (f1["amount_str"], "AMOUNT"),
                ("sharp sharp", None),
            ],
        ),
        (
            "mixed_multi_item_with",
            "sale",
            [
                ("Sold", None),
                (f1["qty"], "QTY"),
                (f1["unit"], "UNIT"),
                (f1["item"], "ITEM"),
                ("na", None),
                (f1["amount_str"], "AMOUNT"),
                ("with", None),
                (f2["qty"], "QTY"),
                (f2["unit"], "UNIT"),
                (f2["item"], "ITEM"),
                ("for", None),
                (f2["amount_str"], "AMOUNT"),
            ],
        ),
        (
            "mixed_expense_pay",
            "expense",
            [
                ("We don pay", None),
                (exp_amt, "AMOUNT"),
                ("for", None),
                (exp_item, "ITEM"),
                ("this morning", None),
            ],
        ),
    ]

    pool_by_lang = {
        "en": en_templates,
        "pcm": pcm_templates,
        "mixed": mixed_templates,
    }
    template_id, note_type, segments = rng.choice(pool_by_lang[language])
    bio = build_bio_from_segments(segments)

    record: dict[str, Any] = {
        "note_id": f"syn_{note_index:04d}",
        "text": bio["text"],
        "tokens": bio["tokens"],
        "token_spans": bio["token_spans"],
        "bio_tags": bio["bio_tags"],
        "entities": bio["entities"],
        "language": language,
        "source": "synthetic",
        "note_type": note_type,
        "template_id": template_id,
        "trader_id": None,
    }
    validate_bio_record(record)
    return record


def _allocate_language_counts(
    count: int,
    ratios: Mapping[str, float] = DEFAULT_LANGUAGE_RATIOS,
) -> dict[str, int]:
    """Allocate integer note counts across ``en``, ``pcm``, ``mixed`` summing to ``count``."""
    if count < 1:
        msg = f"count must be >= 1, got {count}."
        raise ValueError(msg)
    invalid = set(ratios.keys()) - set(ALLOWED_LANGUAGES)
    if invalid:
        msg = (
            f"Out-of-scope language keys in ratios: {sorted(invalid)}. Allowed: {ALLOWED_LANGUAGES}"
        )
        raise ValueError(msg)

    total_weight = sum(float(ratios.get(lang, 0.0)) for lang in ALLOWED_LANGUAGES)
    if total_weight <= 0.0:
        msg = "Sum of language ratios must be positive."
        raise ValueError(msg)

    raw_targets = {
        lang: (float(ratios.get(lang, 0.0)) / total_weight) * count for lang in ALLOWED_LANGUAGES
    }
    counts = {lang: int(val) for lang, val in raw_targets.items()}
    remainder = count - sum(counts.values())
    # Largest-remainder tie-breaking in canonical order
    order = sorted(
        ALLOWED_LANGUAGES,
        key=lambda lang: (raw_targets[lang] - counts[lang], -ALLOWED_LANGUAGES.index(lang)),
        reverse=True,
    )
    for lang in order[:remainder]:
        counts[lang] += 1
    return counts


def generate_synthetic_notes(
    *,
    count: int = DEFAULT_COUNT,
    seed: int | None = None,
    language_ratios: Mapping[str, float] = DEFAULT_LANGUAGE_RATIOS,
) -> list[dict[str, Any]]:
    """Generate ``count`` deterministic synthetic Nigerian retail notes with BIO annotations.

    Strict language scope (thesis Section 1.5, ``docs/MULTILINGUAL.md`` §1):
    only ``en`` (~40%), ``pcm`` (~40%), and ``mixed`` (~20%).
    """
    resolved_seed = resolve_seed(seed)
    rng = random.Random(resolved_seed)  # noqa: S311 - deterministic experiment RNG

    lang_counts = _allocate_language_counts(count, language_ratios)
    language_schedule: list[str] = []
    for lang in ALLOWED_LANGUAGES:
        language_schedule.extend([lang] * lang_counts[lang])
    rng.shuffle(language_schedule)

    notes: list[dict[str, Any]] = []
    for idx, lang in enumerate(language_schedule, start=1):
        notes.append(_generate_one_note(language=lang, note_index=idx, rng=rng))
    return notes


def write_notes_jsonl(notes: Sequence[Mapping[str, Any]], output_path: Path) -> Path:
    """Write note records to JSONL (one compact UTF-8 JSON object per line)."""
    out = output_path.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(note, ensure_ascii=False) for note in notes]
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate seeded synthetic English/Nigerian Pidgin/Mixed retail notes "
            "with character-level BIO annotations (E06-S3)."
        )
    )
    parser.add_argument(
        "--count",
        type=int,
        default=DEFAULT_COUNT,
        help=f"Number of synthetic notes to generate (default: {DEFAULT_COUNT}).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Deterministic seed override (defaults to GLOBAL_SEED env var or 42).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output JSONL file path (do not commit generated raw notes).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.notes.generate_synthetic``."""
    args = _build_parser().parse_args(argv)
    notes = generate_synthetic_notes(count=args.count, seed=args.seed)
    out_path = write_notes_jsonl(notes, args.output)
    counts_by_lang = {
        lang: sum(1 for n in notes if n["language"] == lang) for lang in ALLOWED_LANGUAGES
    }
    print(
        f"Generated {len(notes)} synthetic notes (seed={resolve_seed(args.seed)}): "
        f"{counts_by_lang} -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
