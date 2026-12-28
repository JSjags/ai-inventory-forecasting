"""Unit tests for E07 extraction models, NFR5 LLM guard, BIO/F1/cost scoring, and /extract serving.

Covers:
- TestNFR5_GeminiClientRefusesOutsideExperimentEnv: NFR5 / E12-S4 guard, prompt structure,
  JSON response parsing, and zero pipeline imports in ``app/``.
- TestO3_BioSpanRoundtripAndExactF1: Table 3.10 BIO labels, exact span/BIO round-trip,
  exact entity-level P/R/F1, first-sub-word alignment (-100), early stopping, 3-seed summary,
  prediction CSV/JSONL scoring (overall, per-entity, per-language, per-source, errors),
  and Equation 3.7 ``compute_c1000`` + AfroXLMR server cost + latency stats.
- TestTC9_TC13_ExtractEndpointServingAnd503: 401 auth (TC13), 503 when unstaged (TC9),
  and 200 ``ExtractResponse`` + ``/health`` version reporting when a ``rule_test`` manifest
  is staged under ``MODELS_DIR/extract/``.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.extraction import reset_extractor_cache
from app.main import app
from pipelines.extraction.bio import (
    BIO_LABELS,
    ENTITY_TYPES,
    LABEL2ID,
    bio_tags_to_spans,
    exact_entity_f1,
    spans_to_bio_tags,
    tokenize_with_offsets,
)
from pipelines.extraction.cost import (
    compute_c1000,
    compute_c1000_from_records,
    compute_latency_stats,
    compute_server_cost_per_1000,
    hourly_cost_from_monthly,
)
from pipelines.extraction.llm_gemini import (
    FEW_SHOT_EXAMPLES,
    GeminiExtractor,
    assert_note_privacy_eligible,
    build_extraction_prompt,
    guard_experiment_env,
    parse_llm_json_response,
)
from pipelines.extraction.score import (
    export_error_examples,
    load_predictions,
    score_predictions,
    write_predictions_csv,
)
from pipelines.extraction.train import (
    DEFAULT_LEARNING_RATES,
    DEFAULT_SEEDS,
    IGNORE_INDEX,
    EarlyStoppingState,
    TrainingConfig,
    align_labels_first_subword,
    decode_first_subword_predictions,
    summarize_seed_runs,
    write_extract_artifacts_metadata,
)

client = TestClient(app)
DEFAULT_HEADERS = {"X-Internal-Key": "change-me"}
ML_ROOT = Path(__file__).resolve().parent.parent


class TestNFR5_GeminiClientRefusesOutsideExperimentEnv:  # noqa: N801
    """NFR5 / E12-S4: Gemini LLM client MUST refuse unless APP_ENV=experiment & enabled."""

    @pytest.mark.parametrize(
        ("app_env", "enabled"),
        [
            ("production", "true"),
            ("development", "true"),
            ("staging", "true"),
            ("experiment", "false"),
            ("experiment", ""),
            ("production", "false"),
            ("development", "false"),
        ],
    )
    def test_guard_refuses_outside_experiment_env(
        self,
        monkeypatch: pytest.MonkeyPatch,
        app_env: str,
        enabled: str,
    ) -> None:
        monkeypatch.setenv("APP_ENV", app_env)
        monkeypatch.setenv("LLM_COMPARISON_ENABLED", enabled)

        with pytest.raises(RuntimeError, match="NFR5"):
            guard_experiment_env()

        with pytest.raises(RuntimeError, match="NFR5"):
            GeminiExtractor()

    def test_guard_refuses_when_env_vars_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.delenv("LLM_COMPARISON_ENABLED", raising=False)

        with pytest.raises(RuntimeError, match="NFR5"):
            guard_experiment_env()

    def test_guard_allows_only_experiment_and_enabled_true(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APP_ENV", "experiment")
        monkeypatch.setenv("LLM_COMPARISON_ENABLED", "true")

        guard_experiment_env()
        extractor = GeminiExtractor(client=object())
        assert extractor.model_name

    def test_prompt_has_all_definitions_and_five_worked_examples(self) -> None:
        assert len(FEW_SHOT_EXAMPLES) == 5
        langs = {ex["language"] for ex in FEW_SHOT_EXAMPLES}
        assert langs == {"en", "pcm", "mixed"}

        prompt = build_extraction_prompt("I don sell 2 carton Indomie for 30k")
        for ent in ENTITY_TYPES:
            assert ent in prompt
        for ex in FEW_SHOT_EXAMPLES:
            assert ex["note"] in prompt

    def test_gemini_json_parse_and_privacy_guard(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "experiment")
        monkeypatch.setenv("LLM_COMPARISON_ENABLED", "true")

        note_text = "I don sell 4 pack Peak milk, 2,500 each"
        raw_json = json.dumps(
            {
                "spans": [
                    {"type": "QTY", "text": "4"},
                    {"type": "UNIT", "text": "pack"},
                    {"type": "ITEM", "text": "Peak milk"},
                    {"type": "PRICE", "text": "2,500"},
                ]
            }
        )
        spans = parse_llm_json_response(f"```json\n{raw_json}\n```", note_text)
        assert [(s["type"], s["text"]) for s in spans] == [
            ("QTY", "4"),
            ("UNIT", "pack"),
            ("ITEM", "Peak milk"),
            ("PRICE", "2,500"),
        ]
        for s in spans:
            assert note_text[s["start"] : s["end"]] == s["text"]

        # Privacy guard rejects non-anonymised or unconsented notes.
        assert_note_privacy_eligible({"source": "synthetic", "text": note_text})
        with pytest.raises(ValueError, match="Privacy guard"):
            assert_note_privacy_eligible(
                {"source": "collected", "anonymised": False, "text": note_text}
            )
        with pytest.raises(ValueError, match="Privacy guard"):
            assert_note_privacy_eligible(
                {"source": "collected", "consented": False, "text": note_text}
            )

    def test_serving_app_never_imports_pipelines(self) -> None:
        """Verify NFR5 architectural rule: app/ has zero imports from pipelines/."""
        for py_file in (ML_ROOT / "app").rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("pipelines"), (
                            f"{py_file} must not import {alias.name}"
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert not mod.startswith("pipelines"), f"{py_file} must not import from {mod}"


class TestO3_BioSpanRoundtripAndExactF1:  # noqa: N801
    """Objective 3: BIO schema, exact F1, training helpers, score.py, and Eq 3.7 cost."""

    def test_bio_labels_match_thesis_table_3_10(self) -> None:
        assert BIO_LABELS == [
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

    def test_spans_bio_roundtrip_exact_character_offsets(self) -> None:
        text = "I don sell 4 pack Peak milk, 2,500 each"
        tokens, offsets = tokenize_with_offsets(text)
        gold_spans = [
            {"type": "QTY", "text": "4", "start": 11, "end": 12},
            {"type": "UNIT", "text": "pack", "start": 13, "end": 17},
            {"type": "ITEM", "text": "Peak milk", "start": 18, "end": 27},
            {"type": "PRICE", "text": "2,500", "start": 29, "end": 34},
        ]
        for s in gold_spans:
            assert text[s["start"] : s["end"]] == s["text"]

        tags = spans_to_bio_tags(text, tokens, gold_spans, token_offsets=offsets)
        assert tags == [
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

        recovered = bio_tags_to_spans(text, tokens, tags, token_offsets=offsets)
        assert recovered == gold_spans

    def test_exact_entity_f1_strict_boundary_and_type(self) -> None:
        gold = [["O", "B-QTY", "B-UNIT", "B-ITEM", "I-ITEM", "B-AMOUNT"]]
        # Perfect match -> 1.0
        perfect = exact_entity_f1(gold, gold, use_seqeval=False)
        assert perfect["precision"] == pytest.approx(1.0)
        assert perfect["recall"] == pytest.approx(1.0)
        assert perfect["f1"] == pytest.approx(1.0)

        # Partial boundary mismatch on ITEM ("Peak" instead of "Peak milk") and wrong type on AMOUNT
        pred = [["O", "B-QTY", "B-UNIT", "B-ITEM", "O", "B-PRICE"]]
        res = exact_entity_f1(gold, pred, use_seqeval=False)
        # TP=2 (QTY, UNIT), FP=2 (partial ITEM, PRICE), FN=2 (full ITEM, AMOUNT)
        assert res["tp"] == 2
        assert res["fp"] == 2
        assert res["fn"] == 2
        assert res["precision"] == pytest.approx(0.5)
        assert res["recall"] == pytest.approx(0.5)
        assert res["f1"] == pytest.approx(0.5)
        assert res["per_entity"]["ITEM"]["f1"] == pytest.approx(0.0)
        assert res["per_entity"]["QTY"]["f1"] == pytest.approx(1.0)

    def test_training_recipe_helpers_first_subword_early_stop_and_seeds(
        self, tmp_path: Path
    ) -> None:
        cfg = TrainingConfig()
        assert cfg.max_length == 128
        assert cfg.batch_size == 16
        assert cfg.max_epochs == 20
        assert cfg.early_stopping_patience == 3
        assert cfg.weight_decay == pytest.approx(0.01)
        assert cfg.warmup_ratio == pytest.approx(0.10)
        assert DEFAULT_LEARNING_RATES == (2e-5, 3e-5, 5e-5)
        assert DEFAULT_SEEDS == (42, 43, 44)

        # First-sub-word alignment: [CLS], w0_a, w0_b, w1_a, w2_a, w2_b, [SEP]
        word_ids = [None, 0, 0, 1, 2, 2, None]
        word_labels = [LABEL2ID["B-QTY"], LABEL2ID["B-ITEM"], LABEL2ID["I-ITEM"]]
        aligned = align_labels_first_subword(word_ids, word_labels)
        assert aligned == [
            IGNORE_INDEX,
            LABEL2ID["B-QTY"],
            IGNORE_INDEX,
            LABEL2ID["B-ITEM"],
            LABEL2ID["I-ITEM"],
            IGNORE_INDEX,
            IGNORE_INDEX,
        ]
        decoded = decode_first_subword_predictions(
            word_ids,
            [0, LABEL2ID["B-QTY"], 0, LABEL2ID["B-ITEM"], LABEL2ID["I-ITEM"], 0, 0],
            n_words=3,
        )
        assert decoded == ["B-QTY", "B-ITEM", "I-ITEM"]

        # Early stopping stops after 3 consecutive epochs without improvement.
        es = EarlyStoppingState(patience=3)
        assert es.update(1, 0.70) == (True, False)
        assert es.update(2, 0.75) == (True, False)
        assert es.update(3, 0.74) == (False, False)
        assert es.update(4, 0.75) == (False, False)
        assert es.update(5, 0.72) == (False, True)
        assert es.best_epoch == 2

        seed_summary = summarize_seed_runs({42: 0.84, 43: 0.86, 44: 0.88})
        assert seed_summary["mean_f1"] == pytest.approx(0.86)
        assert seed_summary["spread_f1"] == pytest.approx(0.04)

        labels_path, manifest_path = write_extract_artifacts_metadata(
            tmp_path / "extract" / "v1",
            version="afroxlmr-v1",
            config=cfg,
            best_learning_rate=3e-5,
            best_seed=43,
            val_f1=0.86,
            test_summary=seed_summary,
        )
        assert labels_path.is_file()
        assert manifest_path.is_file()
        assert json.loads(labels_path.read_text(encoding="utf-8"))["labels"] == BIO_LABELS

    def test_score_predictions_csv_breakdown_and_errors(self, tmp_path: Path) -> None:
        records = [
            {
                "note_id": "n1",
                "text": "Sold 3 cartons of Indomie at 15k",
                "language": "en",
                "source": "synthetic",
                "tokens": ["Sold", "3", "cartons", "of", "Indomie", "at", "15k"],
                "gold_tags": ["O", "B-QTY", "B-UNIT", "O", "B-ITEM", "O", "B-AMOUNT"],
                "pred_tags": ["O", "B-QTY", "B-UNIT", "O", "B-ITEM", "O", "B-AMOUNT"],
                "latency_ms": 42.0,
                "model_name": "afroxlmr",
                "model_version": "afroxlmr-v1",
            },
            {
                "note_id": "n2",
                "text": "I don sell 4 pack Peak milk, 2,500 each",
                "language": "pcm",
                "source": "collected",
                "tokens": ["I", "don", "sell", "4", "pack", "Peak", "milk", ",", "2,500", "each"],
                "gold_tags": [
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
                ],
                # Misses "milk" boundary on ITEM -> error note
                "pred_tags": [
                    "O",
                    "O",
                    "O",
                    "B-QTY",
                    "B-UNIT",
                    "B-ITEM",
                    "O",
                    "O",
                    "B-PRICE",
                    "O",
                ],
                "latency_ms": 58.0,
                "model_name": "afroxlmr",
                "model_version": "afroxlmr-v1",
            },
            {
                "note_id": "n3",
                "text": "We don pay ₦5,000 for gen fuel",
                "language": "mixed",
                "source": "synthetic",
                "tokens": ["We", "don", "pay", "₦5,000", "for", "gen", "fuel"],
                "gold_tags": ["O", "O", "O", "B-AMOUNT", "O", "B-ITEM", "I-ITEM"],
                "pred_tags": ["O", "O", "O", "B-AMOUNT", "O", "B-ITEM", "I-ITEM"],
                "latency_ms": 50.0,
                "model_name": "afroxlmr",
                "model_version": "afroxlmr-v1",
            },
        ]
        csv_path = write_predictions_csv(records, tmp_path / "preds.csv")
        loaded = load_predictions(csv_path)
        assert len(loaded) == 3

        report = score_predictions(loaded, model_name="afroxlmr", hardware="Test CPU")
        assert set(report["per_entity"].keys()) == set(ENTITY_TYPES)
        assert set(report["per_language"].keys()) == {"en", "pcm", "mixed"}
        assert set(report["per_source"].keys()) == {"synthetic", "collected"}
        assert report["per_language"]["en"]["f1"] == pytest.approx(1.0)
        assert report["per_language"]["mixed"]["f1"] == pytest.approx(1.0)
        assert report["per_language"]["pcm"]["f1"] == pytest.approx(0.75)
        assert report["per_source"]["synthetic"]["f1"] == pytest.approx(1.0)
        assert report["per_source"]["collected"]["f1"] == pytest.approx(0.75)
        assert report["n_error_notes"] == 1
        assert report["error_examples"][0]["note_id"] == "n2"
        assert report["latency"]["median_ms"] == pytest.approx(50.0)
        assert report["latency"]["meets_nfr2_p95"] is True

        err_csv = export_error_examples(report["error_examples"], tmp_path / "errors.csv")
        assert err_csv.is_file()
        assert "n2" in err_csv.read_text(encoding="utf-8")

    def test_eq_3_7_cost_c1000_server_cost_and_latency(self) -> None:
        # Eq 3.7: 1000 * ((500 / 1e6) * 0.10 + (100 / 1e6) * 0.40) = 0.05 + 0.04 = 0.09 USD
        c1000 = compute_c1000(500.0, 100.0, 0.10, 0.40)
        assert c1000 == pytest.approx(0.09)

        agg = compute_c1000_from_records(
            [
                {"tokens_in": 400, "tokens_out": 80},
                {"tokens_in": 600, "tokens_out": 120},
            ],
            price_per_1m_input=0.10,
            price_per_1m_output=0.40,
        )
        assert agg["c1000_usd"] == pytest.approx(0.09)
        assert agg["avg_input_tokens"] == pytest.approx(500.0)
        assert agg["avg_output_tokens"] == pytest.approx(100.0)

        # AfroXLMR server cost: 360 ms/note -> 360 s = 0.1 hours per 1,000 notes -> $0.01 @ $0.10/hr
        assert compute_server_cost_per_1000(360.0, 0.10) == pytest.approx(0.01)
        assert hourly_cost_from_monthly(7.30) == pytest.approx(0.01)

        lat = compute_latency_stats([10.0, 20.0, 30.0, 40.0, 100.0])
        assert lat["median_ms"] == pytest.approx(30.0)
        assert lat["p95_ms"] == pytest.approx(88.0)
        assert lat["meets_nfr2_p95"] is True

        with pytest.raises(ValueError):
            compute_c1000(-1.0, 10.0, 0.1, 0.4)


class TestTC9_TC13_ExtractEndpointServingAnd503:  # noqa: N801
    """E07-S4 serving: 401 auth (TC13), 503 when unstaged (TC9), and 200 with rule_test manifest."""

    def test_tc13_extract_requires_internal_key(self) -> None:
        resp_missing = client.post("/extract", json={"text": "Sold 3 cartons of Indomie"})
        assert resp_missing.status_code == 401
        assert (
            client.post(
                "/extract",
                headers={"X-Internal-Key": "wrong-key"},
                json={"text": "Sold 3 cartons of Indomie"},
            ).status_code
            == 401
        )

    def test_tc9_returns_503_when_no_extract_model_staged(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reset_extractor_cache()
        monkeypatch.setenv("MODELS_DIR", str(tmp_path))

        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert "extract" not in health_resp.json()["models"]

        resp = client.post(
            "/extract",
            headers=DEFAULT_HEADERS,
            json={"text": "I don sell 4 pack Peak milk, 2,500 each"},
        )
        assert resp.status_code == 503
        assert resp.json() == {"detail": "extraction model not loaded"}

    def test_staged_rule_test_manifest_serves_extract_and_reports_health(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reset_extractor_cache()
        manifest_dir = tmp_path / "extract" / "v1"
        manifest_dir.mkdir(parents=True)
        (manifest_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "version": "afroxlmr-rule-test-v1",
                    "backend": "rule_test",
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("MODELS_DIR", str(tmp_path))

        # /health reports extract model version from manifest.
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {
            "status": "ok",
            "models": {"extract": "afroxlmr-rule-test-v1"},
        }

        # Pidgin worked example (thesis Table 3.10 / TC1).
        pidgin_text = "I don sell 4 pack Peak milk, 2,500 each"
        resp = client.post("/extract", headers=DEFAULT_HEADERS, json={"text": pidgin_text})
        assert resp.status_code == 200
        body = resp.json()
        assert body["model_version"] == "afroxlmr-rule-test-v1"
        spans = body["spans"]
        assert [(s["type"], s["text"]) for s in spans] == [
            ("QTY", "4"),
            ("UNIT", "pack"),
            ("ITEM", "Peak milk"),
            ("PRICE", "2,500"),
        ]
        for s in spans:
            assert pidgin_text[s["start"] : s["end"]] == s["text"]

        # English sale example.
        en_text = "Sold 3 cartons of Indomie at 15k"
        resp_en = client.post("/extract", headers=DEFAULT_HEADERS, json={"text": en_text})
        assert resp_en.status_code == 200
        spans_en = resp_en.json()["spans"]
        assert [(s["type"], s["text"]) for s in spans_en] == [
            ("QTY", "3"),
            ("UNIT", "cartons"),
            ("ITEM", "Indomie"),
            ("AMOUNT", "15k"),
        ]
        for s in spans_en:
            assert en_text[s["start"] : s["end"]] == s["text"]

        # Empty note text rejected with 422 per openapi.ml.yaml.
        bad_resp = client.post("/extract", headers=DEFAULT_HEADERS, json={"text": ""})
        assert bad_resp.status_code == 422
        reset_extractor_cache()
