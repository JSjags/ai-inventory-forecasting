"""AfroXLMR-base token-classification fine-tuning script (E07-S1, thesis Section 3.6.2).

Implements the exact thesis Section 3.6.2 training recipe:
- Backbone: ``Davlan/afro-xlmr-base`` with an 11-label BIO token-classification head.
- First-sub-word labelling (``-100`` ignore index on continuation sub-words & special tokens).
- Max sequence length: ``128`` sub-word pieces.
- Optimiser: ``AdamW`` with weight decay ``0.01`` and linear schedule with ``10%`` warm-up.
- Batch size: ``16``, up to ``20`` epochs, early stopping after ``3`` epochs without
  validation entity-level F1 improvement.
- Learning-rate sweep over ``{2e-5, 3e-5, 5e-5}`` selected on validation F1.
- Final setting trained across three seeds ``{42, 43, 44}`` (Assumption A8); mean and
  spread of test F1 reported.
- Resumable checkpoints; saves ``save_pretrained`` weights/tokenizer + ``labels.json``
  + ``manifest.json`` under ``MODELS_DIR/extract/<version>/``.

Heavy NLP packages (``torch``, ``transformers``) are imported lazily so base serving
code and unit tests run offline without GPU or training extras installed.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from pipelines.extraction.bio import (
    BIO_LABELS,
    ID2LABEL,
    LABEL2ID,
    exact_entity_f1,
)
from pipelines.extraction.score import write_predictions_csv

DEFAULT_MODEL_NAME = "Davlan/afro-xlmr-base"
DEFAULT_MAX_LENGTH = 128
DEFAULT_BATCH_SIZE = 16
DEFAULT_MAX_EPOCHS = 20
DEFAULT_EARLY_STOPPING_PATIENCE = 3
DEFAULT_WEIGHT_DECAY = 0.01
DEFAULT_WARMUP_RATIO = 0.10
DEFAULT_LEARNING_RATES: tuple[float, ...] = (2e-5, 3e-5, 5e-5)
DEFAULT_SEEDS: tuple[int, ...] = (42, 43, 44)  # Assumption A8 (contracts/assumptions.yaml)
DEFAULT_MODEL_VERSION = "afroxlmr-v1"
IGNORE_INDEX = -100


class MissingNLPDependencyError(ImportError):
    """Raised when optional NLP training packages (``torch`` / ``transformers``) are missing."""


@dataclass(frozen=True, slots=True)
class TrainingConfig:
    """Thesis Section 3.6.2 hyperparameters for AfroXLMR-base token classification."""

    model_name: str = DEFAULT_MODEL_NAME
    max_length: int = DEFAULT_MAX_LENGTH
    batch_size: int = DEFAULT_BATCH_SIZE
    max_epochs: int = DEFAULT_MAX_EPOCHS
    early_stopping_patience: int = DEFAULT_EARLY_STOPPING_PATIENCE
    weight_decay: float = DEFAULT_WEIGHT_DECAY
    warmup_ratio: float = DEFAULT_WARMUP_RATIO
    learning_rates: tuple[float, ...] = DEFAULT_LEARNING_RATES
    seeds: tuple[int, ...] = DEFAULT_SEEDS
    model_version: str = DEFAULT_MODEL_VERSION


@dataclass
class EarlyStoppingState:
    """Tracks validation F1 progress and triggers early stop after ``patience`` stale epochs."""

    patience: int = DEFAULT_EARLY_STOPPING_PATIENCE
    min_delta: float = 0.0
    best_f1: float = -1.0
    best_epoch: int = 0
    epochs_without_improvement: int = 0

    def update(self, epoch: int, val_f1: float) -> tuple[bool, bool]:
        """Record ``val_f1`` for ``epoch`` and return ``(improved, should_stop)``."""
        if val_f1 > self.best_f1 + self.min_delta:
            self.best_f1 = float(val_f1)
            self.best_epoch = int(epoch)
            self.epochs_without_improvement = 0
            return True, False
        self.epochs_without_improvement += 1
        return False, self.epochs_without_improvement >= self.patience


def align_labels_first_subword(
    word_ids: Sequence[int | None],
    word_label_ids: Sequence[int],
    *,
    ignore_index: int = IGNORE_INDEX,
) -> list[int]:
    """Align word-level BIO label IDs to sub-word tokens (first-sub-word labelling).

    Thesis Section 3.6.2:
    - Special tokens (``word_id is None``) receive ``-100``.
    - The first sub-word piece of each word receives the word's BIO label ID.
    - Continuation sub-word pieces (``word_id == prev_word_id``) receive ``-100``.
    """
    aligned: list[int] = []
    prev_word_id: int | None = None
    n_words = len(word_label_ids)

    for word_id in word_ids:
        if word_id is None:
            aligned.append(ignore_index)
        elif word_id != prev_word_id:
            if word_id < 0 or word_id >= n_words:
                msg = f"word_id {word_id} out of range for {n_words} word labels."
                raise IndexError(msg)
            aligned.append(int(word_label_ids[word_id]))
        else:
            aligned.append(ignore_index)
        prev_word_id = word_id

    return aligned


def decode_first_subword_predictions(
    word_ids: Sequence[int | None],
    pred_label_ids: Sequence[int],
    n_words: int,
    *,
    id2label: Mapping[int, str] = ID2LABEL,
) -> list[str]:
    """Recover word-level BIO tag sequence from first-sub-word token predictions.

    Words truncated beyond ``max_length=128`` default to ``"O"`` so sequence lengths
    always match gold token lists for exact-match evaluation.
    """
    if len(word_ids) != len(pred_label_ids):
        msg = f"word_ids ({len(word_ids)}) and pred_label_ids ({len(pred_label_ids)}) must match."
        raise ValueError(msg)

    tags = ["O"] * n_words
    prev_word_id: int | None = None
    for word_id, pred_id in zip(word_ids, pred_label_ids, strict=True):
        if word_id is None or word_id == prev_word_id:
            prev_word_id = word_id
            continue
        if 0 <= word_id < n_words:
            tags[word_id] = str(id2label.get(int(pred_id), "O"))
        prev_word_id = word_id
    return tags


def summarize_seed_runs(seed_f1s: Mapping[int, float]) -> dict[str, Any]:
    """Compute mean, std, min, max, and spread across seeds {42, 43, 44} (A8)."""
    if not seed_f1s:
        msg = "seed_f1s must not be empty."
        raise ValueError(msg)
    ordered_seeds = sorted(seed_f1s.keys())
    values = np.asarray([float(seed_f1s[s]) for s in ordered_seeds], dtype=np.float64)
    min_val = float(np.min(values))
    max_val = float(np.max(values))
    return {
        "per_seed": {str(s): float(seed_f1s[s]) for s in ordered_seeds},
        "mean_f1": float(np.mean(values)),
        "std_f1": float(np.std(values, ddof=0)),
        "min_f1": min_val,
        "max_f1": max_val,
        "spread_f1": max_val - min_val,
    }


def _get_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def resolve_models_dir(models_dir: Path | str | None = None) -> Path:
    """Resolve ``MODELS_DIR`` from explicit argument, environment, or default ``models``."""
    if models_dir is not None:
        return Path(models_dir).expanduser().resolve()
    env_dir = os.environ.get("MODELS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return Path("models").resolve()


def write_extract_artifacts_metadata(
    target_dir: Path,
    *,
    version: str,
    config: TrainingConfig,
    best_learning_rate: float,
    best_seed: int,
    val_f1: float,
    test_summary: Mapping[str, Any] | None = None,
    backend: str = "hf_token_classification",
) -> tuple[Path, Path]:
    """Write ``labels.json`` and ``manifest.json`` under ``MODELS_DIR/extract/<version>/``."""
    out_dir = target_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    labels_payload = {
        "labels": BIO_LABELS,
        "label2id": LABEL2ID,
        "id2label": {str(k): v for k, v in ID2LABEL.items()},
    }
    labels_path = out_dir / "labels.json"
    labels_path.write_text(
        json.dumps(labels_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    manifest_payload: dict[str, Any] = {
        "version": version,
        "backend": backend,
        "model_name": config.model_name,
        "labels_file": "labels.json",
        "max_length": config.max_length,
        "best_learning_rate": float(best_learning_rate),
        "best_seed": int(best_seed),
        "seeds": list(config.seeds),
        "val_f1": float(val_f1),
        "test_summary": dict(test_summary) if test_summary is not None else None,
        "hyperparameters": {
            "batch_size": config.batch_size,
            "max_epochs": config.max_epochs,
            "early_stopping_patience": config.early_stopping_patience,
            "weight_decay": config.weight_decay,
            "warmup_ratio": config.warmup_ratio,
            "learning_rates_swept": list(config.learning_rates),
        },
        "trained_at": datetime.now(UTC).isoformat(),
        "git_commit": _get_git_commit(),
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return labels_path, manifest_path


def _import_nlp_deps() -> tuple[Any, Any]:
    """Lazily import ``torch`` and ``transformers`` with a helpful installation error."""
    try:
        import torch  # type: ignore[import-not-found]
        import transformers  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "torch and transformers are required for AfroXLMR fine-tuning. "
            "Install the nlp extra with: `cd services/ml && uv sync --extra nlp`."
        )
        raise MissingNLPDependencyError(msg) from exc
    return torch, transformers


def _set_all_seeds(seed: int, torch_mod: Any, transformers_mod: Any) -> None:
    """Set Python, NumPy, PyTorch, and Transformers RNG seeds (docs/ML_PLAN.md §4)."""
    random.seed(seed)
    np.random.seed(seed)
    torch_mod.manual_seed(seed)
    if torch_mod.cuda.is_available():
        torch_mod.cuda.manual_seed_all(seed)
    transformers_mod.set_seed(seed)


def _load_split_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.expanduser().resolve().read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            records.append(json.loads(stripped))
    return records


def _encode_dataset(
    records: Sequence[Mapping[str, Any]],
    tokenizer: Any,
    max_length: int,
) -> list[dict[str, Any]]:
    encoded: list[dict[str, Any]] = []
    for rec in records:
        tokens = [str(tok) for tok in rec["tokens"]]
        tags = [str(tag) for tag in rec["bio_tags"]]
        label_ids = [LABEL2ID[tag] for tag in tags]
        batch_enc = tokenizer(
            tokens,
            is_split_into_words=True,
            truncation=True,
            max_length=max_length,
            padding="max_length",
        )
        word_ids = batch_enc.word_ids(batch_index=0)
        aligned_labels = align_labels_first_subword(word_ids, label_ids)
        encoded.append(
            {
                "input_ids": batch_enc["input_ids"],
                "attention_mask": batch_enc["attention_mask"],
                "labels": aligned_labels,
                "word_ids": word_ids,
                "n_words": len(tokens),
                "gold_tags": tags,
                "record": rec,
            }
        )
    return encoded


def _evaluate_model(
    model: Any,
    encoded_split: Sequence[Mapping[str, Any]],
    *,
    batch_size: int,
    device: Any,
    torch_mod: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    model.eval()
    y_true: list[list[str]] = []
    y_pred: list[list[str]] = []
    pred_records: list[dict[str, Any]] = []

    with torch_mod.no_grad():
        for start in range(0, len(encoded_split), batch_size):
            batch = encoded_split[start : start + batch_size]
            input_ids = torch_mod.tensor(
                [item["input_ids"] for item in batch], dtype=torch_mod.long, device=device
            )
            attention_mask = torch_mod.tensor(
                [item["attention_mask"] for item in batch], dtype=torch_mod.long, device=device
            )
            t0 = time.perf_counter()
            outputs = model(input_ids=input_ids, attention_mask=attention_mask)
            batch_ms = (time.perf_counter() - t0) * 1000.0
            per_note_ms = batch_ms / max(1, len(batch))

            preds = outputs.logits.argmax(dim=-1).cpu().tolist()
            for item, pred_ids in zip(batch, preds, strict=True):
                decoded = decode_first_subword_predictions(
                    item["word_ids"], pred_ids, int(item["n_words"])
                )
                y_true.append(list(item["gold_tags"]))
                y_pred.append(decoded)
                rec = item["record"]
                pred_records.append(
                    {
                        "note_id": str(rec.get("note_id", "")),
                        "text": str(rec.get("text", "")),
                        "language": str(rec.get("language", "en")),
                        "source": str(rec.get("source", "synthetic")),
                        "tokens": list(rec.get("tokens", [])),
                        "gold_tags": list(item["gold_tags"]),
                        "pred_tags": decoded,
                        "latency_ms": per_note_ms,
                        "model_name": "afroxlmr",
                    }
                )

    metrics = exact_entity_f1(y_true, y_pred)
    return metrics, pred_records


def train_single_run(
    *,
    train_records: Sequence[Mapping[str, Any]],
    val_records: Sequence[Mapping[str, Any]],
    learning_rate: float,
    seed: int,
    config: TrainingConfig,
    checkpoint_dir: Path,
) -> dict[str, Any]:
    """Fine-tune AfroXLMR-base for one ``(learning_rate, seed)`` pair with resume support."""
    torch_mod, transformers_mod = _import_nlp_deps()
    _set_all_seeds(seed, torch_mod, transformers_mod)

    ckpt_dir = checkpoint_dir.expanduser().resolve()
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    state_file = ckpt_dir / "trainer_state.json"
    best_model_dir = ckpt_dir / "best"

    tokenizer = transformers_mod.AutoTokenizer.from_pretrained(config.model_name)
    train_encoded = _encode_dataset(train_records, tokenizer, config.max_length)
    val_encoded = _encode_dataset(val_records, tokenizer, config.max_length)

    device = torch_mod.device("cuda" if torch_mod.cuda.is_available() else "cpu")

    # Resume from saved checkpoint if present and unfinished.
    start_epoch = 1
    early_stop = EarlyStoppingState(patience=config.early_stopping_patience)
    history: list[dict[str, float | int]] = []

    if state_file.is_file() and best_model_dir.is_dir():
        saved_state = json.loads(state_file.read_text(encoding="utf-8"))
        if saved_state.get("completed"):
            return dict(saved_state)
        start_epoch = int(saved_state.get("last_epoch", 0)) + 1
        early_stop.best_f1 = float(saved_state.get("best_val_f1", -1.0))
        early_stop.best_epoch = int(saved_state.get("best_epoch", 0))
        early_stop.epochs_without_improvement = int(
            saved_state.get("epochs_without_improvement", 0)
        )
        history = list(saved_state.get("history", []))
        model = transformers_mod.AutoModelForTokenClassification.from_pretrained(best_model_dir)
    else:
        model = transformers_mod.AutoModelForTokenClassification.from_pretrained(
            config.model_name,
            num_labels=len(BIO_LABELS),
            id2label=ID2LABEL,
            label2id=LABEL2ID,
        )

    model.to(device)
    optimizer = torch_mod.optim.AdamW(
        model.parameters(),
        lr=learning_rate,
        weight_decay=config.weight_decay,
    )
    steps_per_epoch = max(1, (len(train_encoded) + config.batch_size - 1) // config.batch_size)
    total_steps = steps_per_epoch * config.max_epochs
    warmup_steps = int(total_steps * config.warmup_ratio)
    scheduler = transformers_mod.get_linear_schedule_with_warmup(
        optimizer,
        num_warmup_steps=warmup_steps,
        num_training_steps=total_steps,
    )

    rng = random.Random(seed)  # noqa: S311 - deterministic batch shuffling

    for epoch in range(start_epoch, config.max_epochs + 1):
        model.train()
        order = list(range(len(train_encoded)))
        rng.shuffle(order)
        total_loss = 0.0
        n_batches = 0

        for start in range(0, len(order), config.batch_size):
            batch = [train_encoded[i] for i in order[start : start + config.batch_size]]
            input_ids = torch_mod.tensor(
                [item["input_ids"] for item in batch], dtype=torch_mod.long, device=device
            )
            attention_mask = torch_mod.tensor(
                [item["attention_mask"] for item in batch], dtype=torch_mod.long, device=device
            )
            labels = torch_mod.tensor(
                [item["labels"] for item in batch], dtype=torch_mod.long, device=device
            )

            optimizer.zero_grad()
            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            loss = outputs.loss
            loss.backward()
            torch_mod.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            scheduler.step()

            total_loss += float(loss.item())
            n_batches += 1

        val_metrics, _ = _evaluate_model(
            model,
            val_encoded,
            batch_size=config.batch_size,
            device=device,
            torch_mod=torch_mod,
        )
        val_f1 = float(val_metrics["f1"])
        improved, should_stop = early_stop.update(epoch, val_f1)
        history.append(
            {
                "epoch": epoch,
                "train_loss": total_loss / max(1, n_batches),
                "val_f1": val_f1,
                "val_precision": float(val_metrics["precision"]),
                "val_recall": float(val_metrics["recall"]),
            }
        )

        if improved:
            best_model_dir.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(best_model_dir)
            tokenizer.save_pretrained(best_model_dir)

        state_payload: dict[str, Any] = {
            "learning_rate": learning_rate,
            "seed": seed,
            "last_epoch": epoch,
            "best_epoch": early_stop.best_epoch,
            "best_val_f1": early_stop.best_f1,
            "epochs_without_improvement": early_stop.epochs_without_improvement,
            "completed": bool(should_stop or epoch == config.max_epochs),
            "best_model_dir": str(best_model_dir),
            "history": history,
        }
        state_file.write_text(json.dumps(state_payload, indent=2) + "\n", encoding="utf-8")
        if should_stop:
            break

    final_state: dict[str, Any] = dict(json.loads(state_file.read_text(encoding="utf-8")))
    return final_state


def run_training_pipeline(
    *,
    train_path: Path,
    val_path: Path,
    test_path: Path | None,
    models_dir: Path,
    work_dir: Path,
    config: TrainingConfig = TrainingConfig(),
    predictions_out: Path | None = None,
    run_record_out: Path | None = None,
) -> dict[str, Any]:
    """Run LR sweep {2e-5, 3e-5, 5e-5} on val F1, 3-seed {42, 43, 44} training, and export."""
    torch_mod, transformers_mod = _import_nlp_deps()

    train_records = _load_split_jsonl(train_path)
    val_records = _load_split_jsonl(val_path)
    test_records = _load_split_jsonl(test_path) if test_path is not None else None

    sweep_seed = config.seeds[0]
    sweep_results: list[dict[str, Any]] = []
    for lr in config.learning_rates:
        run_res = train_single_run(
            train_records=train_records,
            val_records=val_records,
            learning_rate=lr,
            seed=sweep_seed,
            config=config,
            checkpoint_dir=work_dir / f"sweep_lr_{lr:g}_seed_{sweep_seed}",
        )
        sweep_results.append(run_res)

    best_sweep = max(sweep_results, key=lambda r: float(r["best_val_f1"]))
    best_lr = float(best_sweep["learning_rate"])

    # Train final setting across all 3 seeds (42, 43, 44).
    seed_runs: dict[int, dict[str, Any]] = {}
    for seed in config.seeds:
        if seed == sweep_seed:
            seed_runs[seed] = best_sweep
        else:
            seed_runs[seed] = train_single_run(
                train_records=train_records,
                val_records=val_records,
                learning_rate=best_lr,
                seed=seed,
                config=config,
                checkpoint_dir=work_dir / f"final_lr_{best_lr:g}_seed_{seed}",
            )

    val_seed_summary = summarize_seed_runs(
        {seed: float(res["best_val_f1"]) for seed, res in seed_runs.items()}
    )

    best_seed = max(seed_runs.keys(), key=lambda s: float(seed_runs[s]["best_val_f1"]))
    best_ckpt_dir = Path(seed_runs[best_seed]["best_model_dir"])

    # Evaluate each seed on test split if provided and export best model's predictions CSV.
    test_seed_summary: dict[str, Any] | None = None
    if test_records is not None:
        device = torch_mod.device("cuda" if torch_mod.cuda.is_available() else "cpu")
        test_f1s: dict[int, float] = {}
        best_test_preds: list[dict[str, Any]] = []
        for seed, run_info in seed_runs.items():
            ckpt = Path(run_info["best_model_dir"])
            tok = transformers_mod.AutoTokenizer.from_pretrained(ckpt)
            mdl = transformers_mod.AutoModelForTokenClassification.from_pretrained(ckpt)
            mdl.to(device)
            encoded_test = _encode_dataset(test_records, tok, config.max_length)
            metrics, preds = _evaluate_model(
                mdl,
                encoded_test,
                batch_size=config.batch_size,
                device=device,
                torch_mod=torch_mod,
            )
            test_f1s[seed] = float(metrics["f1"])
            if seed == best_seed:
                best_test_preds = preds
        test_seed_summary = summarize_seed_runs(test_f1s)
        if predictions_out is not None:
            for row in best_test_preds:
                row["model_version"] = config.model_version
            write_predictions_csv(best_test_preds, predictions_out)

    # Export best model (save_pretrained + labels.json + manifest.json) under MODELS_DIR/extract/.
    export_dir = resolve_models_dir(models_dir) / "extract" / config.model_version
    export_dir.mkdir(parents=True, exist_ok=True)
    best_tokenizer = transformers_mod.AutoTokenizer.from_pretrained(best_ckpt_dir)
    best_model = transformers_mod.AutoModelForTokenClassification.from_pretrained(best_ckpt_dir)
    best_model.save_pretrained(export_dir)
    best_tokenizer.save_pretrained(export_dir)

    write_extract_artifacts_metadata(
        export_dir,
        version=config.model_version,
        config=config,
        best_learning_rate=best_lr,
        best_seed=best_seed,
        val_f1=float(seed_runs[best_seed]["best_val_f1"]),
        test_summary=test_seed_summary,
    )

    run_record: dict[str, Any] = {
        "config": asdict(config),
        "best_learning_rate": best_lr,
        "best_seed": best_seed,
        "val_seed_summary": val_seed_summary,
        "test_seed_summary": test_seed_summary,
        "export_dir": str(export_dir),
        "git_commit": _get_git_commit(),
        "completed_at": datetime.now(UTC).isoformat(),
    }
    if run_record_out is not None:
        rec_path = run_record_out.expanduser().resolve()
        rec_path.parent.mkdir(parents=True, exist_ok=True)
        rec_path.write_text(
            json.dumps(run_record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    return run_record


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Fine-tune AfroXLMR-base token classification per thesis Section 3.6.2 (E07-S1)."
        )
    )
    parser.add_argument("--train", type=Path, required=True, help="Train JSONL split.")
    parser.add_argument("--val", type=Path, required=True, help="Validation JSONL split.")
    parser.add_argument("--test", type=Path, default=None, help="Optional test JSONL split.")
    parser.add_argument("--models-dir", type=Path, default=None, help="MODELS_DIR root.")
    parser.add_argument(
        "--work-dir", type=Path, default=Path("work/extract_checkpoints"), help="Checkpoint root."
    )
    parser.add_argument("--model-name", type=str, default=DEFAULT_MODEL_NAME)
    parser.add_argument("--version", type=str, default=DEFAULT_MODEL_VERSION)
    parser.add_argument("--max-length", type=int, default=DEFAULT_MAX_LENGTH)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--max-epochs", type=int, default=DEFAULT_MAX_EPOCHS)
    parser.add_argument("--patience", type=int, default=DEFAULT_EARLY_STOPPING_PATIENCE)
    parser.add_argument(
        "--learning-rates",
        type=float,
        nargs="+",
        default=list(DEFAULT_LEARNING_RATES),
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_SEEDS))
    parser.add_argument("--predictions-out", type=Path, default=None)
    parser.add_argument("--run-record-out", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.extraction.train``."""
    args = _build_parser().parse_args(argv)
    config = TrainingConfig(
        model_name=args.model_name,
        max_length=args.max_length,
        batch_size=args.batch_size,
        max_epochs=args.max_epochs,
        early_stopping_patience=args.patience,
        learning_rates=tuple(args.learning_rates),
        seeds=tuple(args.seeds),
        model_version=args.version,
    )
    summary = run_training_pipeline(
        train_path=args.train,
        val_path=args.val,
        test_path=args.test,
        models_dir=resolve_models_dir(args.models_dir),
        work_dir=args.work_dir,
        config=config,
        predictions_out=args.predictions_out,
        run_record_out=args.run_record_out,
    )
    print(
        f"Exported {config.model_version} (best_lr={summary['best_learning_rate']}, "
        f"best_seed={summary['best_seed']}) to {summary['export_dir']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
