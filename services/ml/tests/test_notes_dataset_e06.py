"""Unit tests for E06 multilingual notes guidelines, generator, group split, and Cohen's kappa.

All tests are deterministic, offline, and verify:
- Strict language scope (English, Nigerian Pidgin, mixed ONLY).
- Valid BIO spans & character-offset alignment.
- Zero leakage across train/val/test with Jaccard >= 0.8 + template_id + trader_id grouping.
- Exact Cohen's kappa (thesis Equation 3.1) and < 0.80 warning flag (A3).
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from pipelines.notes.generate_synthetic import (
    ALLOWED_LANGUAGES,
    ENTITY_TYPES,
    VALID_BIO_TAGS,
    generate_synthetic_notes,
    validate_bio_record,
)
from pipelines.notes.kappa import (
    DEFAULT_KAPPA_THRESHOLD,
    cohens_kappa,
    compute_agreement,
    convert_label_studio_export,
    write_disagreement_report,
)
from pipelines.notes.split_dataset import (
    SplitLeakageError,
    assert_no_split_leakage,
    jaccard_similarity,
    normalize_note_text,
    split_notes_dataset,
)

SERVICE_ML_ROOT = Path(__file__).resolve().parents[1]


class TestO3_SyntheticNoteGeneratorSeededAndValidBIO:  # noqa: N801 - requirement-ID class name
    """Verify deterministic generation, strict language scope, and exact BIO offset alignment."""

    def test_generate_120_notes_seed_42_valid_bio_and_reproducible(self) -> None:
        run_a = generate_synthetic_notes(count=120, seed=42)
        run_b = generate_synthetic_notes(count=120, seed=42)
        run_c = generate_synthetic_notes(count=120, seed=99)

        assert len(run_a) == 120
        # Exact reproducibility across two runs with same seed
        assert run_a == run_b
        # Different seed yields different notes
        assert run_a != run_c

        # Strict language scope (en ~40%, pcm ~40%, mixed ~20%; ZERO out-of-scope languages)
        lang_counts = Counter(n["language"] for n in run_a)
        assert set(lang_counts.keys()) == set(ALLOWED_LANGUAGES)
        assert lang_counts["en"] == 48
        assert lang_counts["pcm"] == 48
        assert lang_counts["mixed"] == 24

        # Validate every single note's BIO tags, transitions, token offsets, and entity spans
        for note in run_a:
            assert note["source"] == "synthetic"
            assert isinstance(note["template_id"], str) and note["template_id"]
            assert note["note_type"] in {"sale", "purchase", "expense"}
            validate_bio_record(note)
            for tag in note["bio_tags"]:
                assert tag in VALID_BIO_TAGS
            assert len(note["entities"]) >= 2


class TestO3_SplitDatasetZeroLeakageAndJaccardGrouping:  # noqa: N801 - requirement-ID class name
    """Verify Jaccard >= 0.8 grouping, template/trader atomic groups, zero leakage, and 70/15/15."""

    def test_normalization_and_jaccard_similarity(self) -> None:
        norm_a = normalize_note_text("Sold 3 cartons of Indomie at ₦15,000!")
        norm_b = normalize_note_text("sold 5 cartons of indomie at 25k")
        assert norm_a == "sold <num> cartons of indomie at <num>"
        assert norm_b == "sold <num> cartons of indomie at <num>"
        assert jaccard_similarity(norm_a, norm_b, already_normalized=True) == pytest.approx(1.0)

        sim_near = jaccard_similarity(
            "I don sell 4 pack Peak milk 2,500 each",
            "I don sell 6 pack Peak milk 3,000 each today",
        )
        assert sim_near >= 0.8

    def test_near_duplicates_templates_and_traders_never_leak_across_splits(
        self, tmp_path: Path
    ) -> None:
        # Build a realistic mixed synthetic + collected dataset with explicit near-duplicates
        notes: list[dict[str, Any]] = []
        # 18 synthetic templates x 4 notes each = 72 synthetic notes (en / pcm / mixed)
        langs = ("en", "pcm", "mixed")
        for t_idx in range(18):
            lang = langs[t_idx % 3]
            for j in range(4):
                notes.append(
                    {
                        "note_id": f"syn_{t_idx}_{j}",
                        "text": (
                            f"Template{t_idx} item{j} alpha{t_idx} beta{j} sold {100 + j} naira"
                        ),
                        "language": lang,
                        "source": "synthetic",
                        "template_id": f"tpl_{t_idx}",
                        "trader_id": None,
                    }
                )

        # 9 collected traders x 3 notes each = 27 collected notes
        for tr_idx in range(9):
            lang = langs[tr_idx % 3]
            for j in range(3):
                notes.append(
                    {
                        "note_id": f"col_{tr_idx}_{j}",
                        "text": f"Trader{tr_idx} note{j} unique{tr_idx}_{j} bought {200 + j}k",
                        "language": lang,
                        "source": "collected",
                        "template_id": None,
                        "trader_id": f"trader_{tr_idx}",
                    }
                )

        # Explicit near-duplicate pair (different templates/traders, Jaccard >= 0.8)
        notes.append(
            {
                "note_id": "near_dup_a",
                "text": "Customer buy Peak milk carton Indomie Milo sugar garri rice 5000",
                "language": "pcm",
                "source": "collected",
                "template_id": None,
                "trader_id": "trader_nd_a",
            }
        )
        notes.append(
            {
                "note_id": "near_dup_b",
                "text": "Customer buy Peak milk carton Indomie Milo sugar garri 8000",
                "language": "pcm",
                "source": "collected",
                "template_id": None,
                "trader_id": "trader_nd_b",
            }
        )
        # Exact duplicate after normalisation (different number only) -> must be dropped
        notes.append(
            {
                "note_id": "exact_dup_b",
                "text": "Customer buy Peak milk carton Indomie Milo sugar garri 12000",
                "language": "pcm",
                "source": "collected",
                "template_id": None,
                "trader_id": "trader_nd_c",
            }
        )

        splits, manifest = split_notes_dataset(
            notes,
            seed=42,
            jaccard_threshold=0.8,
            output_dir=tmp_path,
        )

        assert manifest["exact_duplicates_removed"] == 1
        assert manifest["leakage_checks_passed"] is True
        total = manifest["total_deduped_notes"]
        assert total == len(notes) - 1

        # Approximate 70/15/15 proportions
        train_frac = len(splits["train"]) / total
        val_frac = len(splits["val"]) / total
        test_frac = len(splits["test"]) / total
        assert 0.60 <= train_frac <= 0.80
        assert 0.08 <= val_frac <= 0.25
        assert 0.08 <= test_frac <= 0.25

        # Near-duplicate pair MUST land in the exact same split
        split_of: dict[str, str] = {}
        for split_name, split_items in splits.items():
            for item in split_items:
                split_of[str(item["note_id"])] = split_name
        assert split_of["near_dup_a"] == split_of["near_dup_b"]

        # Zero normalised test note in train or val
        train_norms = {n["normalized_text"] for n in splits["train"]}
        val_norms = {n["normalized_text"] for n in splits["val"]}
        test_norms = {n["normalized_text"] for n in splits["test"]}
        assert not (test_norms & train_norms)
        assert not (test_norms & val_norms)
        assert not (train_norms & val_norms)

        # MANIFEST.json written with SHA-256 hashes for all 3 split files
        manifest_path = tmp_path / "MANIFEST.json"
        assert manifest_path.is_file()
        disk_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert set(disk_manifest["sha256"].keys()) == {"train.jsonl", "val.jsonl", "test.jsonl"}
        for fname, digest in disk_manifest["sha256"].items():
            assert (tmp_path / fname).is_file()
            assert len(digest) == 64

        # Verify leakage assertion catches injected leakage
        bad_splits = {
            "train": splits["train"],
            "val": splits["val"],
            "test": [*splits["test"], splits["train"][0]],
        }
        with pytest.raises(SplitLeakageError):
            assert_no_split_leakage(bad_splits, jaccard_threshold=0.8)


class TestO3_CohensKappaCalculation:  # noqa: N801 - requirement-ID class name
    """Verify exact Cohen's kappa (Eq 3.1), entity F1, <0.80 flag (A3), and Label Studio import."""

    def test_identical_annotations_return_kappa_1(self) -> None:
        notes = generate_synthetic_notes(count=15, seed=42)
        report = compute_agreement(notes, notes)
        assert report.token_kappa == pytest.approx(1.0)
        assert report.entity_kappa == pytest.approx(1.0)
        assert report.entity_f1 == pytest.approx(1.0)
        assert report.meets_threshold is True
        assert report.warning is None
        assert report.n_disagreeing_notes == 0
        assert report.disagreements == []

    def test_partial_disagreement_exact_eq_3_1_and_below_threshold_warning(
        self, tmp_path: Path
    ) -> None:
        # Hand-verified Equation 3.1 example:
        # 10 tokens: A = [O, O, B-QTY, B-UNIT, B-ITEM, I-ITEM, O, B-PRICE, O, O]
        #            B = [O, O, B-QTY, B-UNIT, B-ITEM, I-ITEM, O, B-AMOUNT, B-AMOUNT, O]
        # Matches = 8 / 10 -> p_o = 0.8
        # Marginals:
        #   O:        A=5/10, B=4/10 -> 0.20
        #   B-QTY:    A=1/10, B=1/10 -> 0.01
        #   B-UNIT:   A=1/10, B=1/10 -> 0.01
        #   B-ITEM:   A=1/10, B=1/10 -> 0.01
        #   I-ITEM:   A=1/10, B=1/10 -> 0.01
        #   B-PRICE:  A=1/10, B=0/10 -> 0.00
        #   B-AMOUNT: A=0/10, B=2/10 -> 0.00
        # p_e = 0.24, kappa = (0.80 - 0.24) / (1.0 - 0.24) = 0.56 / 0.76
        tokens = ["I", "don", "4", "pack", "Peak", "milk", ",", "2,500", "each", "."]
        tags_a = ["O", "O", "B-QTY", "B-UNIT", "B-ITEM", "I-ITEM", "O", "B-PRICE", "O", "O"]
        tags_b = ["O", "O", "B-QTY", "B-UNIT", "B-ITEM", "I-ITEM", "O", "B-AMOUNT", "B-AMOUNT", "O"]

        kappa_val, p_o, p_e = cohens_kappa(tags_a, tags_b)
        assert p_o == pytest.approx(0.80)
        assert p_e == pytest.approx(0.24)
        assert kappa_val == pytest.approx(0.56 / 0.76)

        rec_a = [{"note_id": "n1", "text": " ".join(tokens), "tokens": tokens, "bio_tags": tags_a}]
        rec_b = [{"note_id": "n1", "text": " ".join(tokens), "tokens": tokens, "bio_tags": tags_b}]
        report = compute_agreement(rec_a, rec_b, threshold=DEFAULT_KAPPA_THRESHOLD)

        assert report.token_kappa == pytest.approx(0.56 / 0.76)
        assert report.meets_threshold is False
        assert report.warning is not None
        assert "0.80" in report.warning
        assert report.n_disagreeing_notes == 1
        assert len(report.disagreements[0]["token_disagreements"]) == 2

        out_path = write_disagreement_report(report, tmp_path / "agreement.json")
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        assert saved["meets_threshold"] is False
        assert saved["n_disagreeing_notes"] == 1

    def test_label_studio_export_conversion(self) -> None:
        text = "I don sell 4 pack Peak milk, 2,500 each"
        ls_export = [
            {
                "id": 1,
                "data": {"note_id": "pilot_01", "text": text},
                "annotations": [
                    {
                        "result": [
                            {"value": {"start": 11, "end": 12, "labels": ["QTY"]}},
                            {"value": {"start": 13, "end": 17, "labels": ["UNIT"]}},
                            {"value": {"start": 18, "end": 27, "labels": ["ITEM"]}},
                            {"value": {"start": 29, "end": 34, "labels": ["PRICE"]}},
                        ]
                    }
                ],
            }
        ]
        converted = convert_label_studio_export(ls_export)
        assert len(converted) == 1
        assert converted[0]["note_id"] == "pilot_01"
        assert converted[0]["bio_tags"] == [
            "O",
            "O",
            "O",
            "B-QTY",
            "B-UNIT",
            "B-ITEM",
            "I-ITEM",
            "O",
            "B-PRICE",
            "O",
        ]


class TestO3_GuidelinesAndLabelStudioConfig:  # noqa: N801 - requirement-ID class name
    """Verify E06-S2 annotation guidelines and Label Studio XML config."""

    def test_label_studio_xml_is_valid_and_has_all_five_entities(self) -> None:
        xml_path = SERVICE_ML_ROOT / "data" / "notes" / "label_studio_config.xml"
        assert xml_path.is_file()
        root = ET.parse(xml_path).getroot()  # noqa: S314 - trusted local repo config
        assert root.tag == "View"
        labels_el = root.find("Labels")
        text_el = root.find("Text")
        assert labels_el is not None
        assert text_el is not None
        assert labels_el.attrib.get("toName") == text_el.attrib.get("name")
        assert text_el.attrib.get("value") == "$text"
        found_labels = [el.attrib["value"] for el in labels_el.findall("Label")]
        assert found_labels == list(ENTITY_TYPES)

    def test_annotation_guidelines_contains_required_rules(self) -> None:
        md_path = SERVICE_ML_ROOT / "data" / "notes" / "ANNOTATION_GUIDELINES.md"
        assert md_path.is_file()
        content = md_path.read_text(encoding="utf-8")
        for required_phrase in (
            "ITEM",
            "QTY",
            "UNIT",
            "PRICE",
            "AMOUNT",
            "naira",
            "Peak milk 400g",
            "each",
            "per",
            "30",
            "0.80",
            "Nigerian Pidgin",
        ):
            assert required_phrase in content
