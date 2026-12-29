"""Normalisation, deduplication, Jaccard >= 0.8 grouping, and 70/15/15 group split.

Implements E06-S4 (thesis Section 3.5.5, ``docs/MULTILINGUAL.md`` §5,
``docs/ML_PLAN.md`` §4, ``contracts/assumptions.yaml`` A2 & A9):
- Normalises note text (lowercase, replace numbers/currency amounts with
  ``<num>``, strip punctuation, collapse whitespace) and removes exact
  normalised duplicates.
- Computes pairwise word-set Jaccard similarity and groups any near-duplicate
  pair with ``Jaccard >= 0.8`` (Assumption A2, ``NOTES_JACCARD_THRESHOLD``)
  via Union-Find alongside ``template_id`` (synthetic) and ``trader_id``
  (collected).
- Splits 70/15/15 into ``train`` / ``val`` / ``test`` by atomic group,
  stratified on ``(source, language)`` using ``StratifiedGroupKFold`` when
  available and feasible, with a deterministic stratified-group allocator
  fallback that requires no optional dependencies.
- Enforces hard zero-leakage assertions: zero normalised text overlap, zero
  group/template/trader overlap, and zero near-duplicate pairs crossing splits.
- Writes ``train.jsonl``, ``val.jsonl``, ``test.jsonl``, and ``MANIFEST.json``
  with counts by split/source/language, seed, threshold, and SHA-256 hashes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pipelines.notes.generate_synthetic import ALLOWED_LANGUAGES, resolve_seed, write_notes_jsonl

DEFAULT_JACCARD_THRESHOLD = 0.8  # Assumption A2 (contracts/assumptions.yaml)
DEFAULT_SPLIT_RATIOS: dict[str, float] = {
    "train": 0.70,
    "val": 0.15,
    "test": 0.15,
}
SPLIT_NAMES: tuple[str, ...] = ("train", "val", "test")

_NUMBER_TOKEN_RE = re.compile(
    r"(?:(?<!\w)(?:₦|ngn|n)\s*|\b)\d+(?:,\d{3})*(?:\.\d+)?k?\b",
    flags=re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9<>]+")
_WHITESPACE_RE = re.compile(r"\s+")


class SplitLeakageError(AssertionError):
    """Raised when any leakage invariant is violated across train/val/test splits."""


def resolve_jaccard_threshold(threshold: float | None = None) -> float:
    """Resolve Jaccard threshold from arg, ``NOTES_JACCARD_THRESHOLD`` env, or 0.8 (A2)."""
    if threshold is not None:
        val = float(threshold)
    else:
        raw = os.environ.get("NOTES_JACCARD_THRESHOLD", "").strip()
        val = float(raw) if raw else DEFAULT_JACCARD_THRESHOLD
    if not (0.0 < val <= 1.0):
        msg = f"Jaccard threshold must be in (0, 1], got {val}."
        raise ValueError(msg)
    return val


def normalize_note_text(text: str) -> str:
    """Normalise note text for deduplication and Jaccard grouping (thesis Section 3.5.5).

    Steps:
    1. Lowercase.
    2. Replace numeric / currency / ``k``-shorthand tokens with ``<num>``.
    3. Strip punctuation and collapse extra whitespace.
    """
    lowered = text.lower()
    masked = _NUMBER_TOKEN_RE.sub(" <num> ", lowered)
    cleaned = _NON_ALNUM_RE.sub(" ", masked)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def jaccard_similarity(text_a: str, text_b: str, *, already_normalized: bool = False) -> float:
    """Compute word-set Jaccard similarity ``|A ∩ B| / |A ∪ B|`` between two notes."""
    norm_a = text_a if already_normalized else normalize_note_text(text_a)
    norm_b = text_b if already_normalized else normalize_note_text(text_b)
    set_a = set(norm_a.split())
    set_b = set(norm_b.split())
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    if not union:
        return 0.0
    return float(len(set_a & set_b) / len(union))


class _UnionFind:
    """Disjoint Set Union with path compression and union by rank."""

    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def deduplicate_and_group_notes(
    notes: Sequence[Mapping[str, Any]],
    *,
    jaccard_threshold: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Remove exact normalised duplicates and build Union-Find groups (E06-S4).

    Groups merge:
    - All notes sharing the same non-empty ``template_id`` (synthetic).
    - All notes sharing the same non-empty ``trader_id`` (collected).
    - Every near-duplicate pair with word-set ``Jaccard >= jaccard_threshold`` (A2: 0.8).

    Returns ``(deduped_notes_with_group_id, exact_duplicates_removed)``.
    """
    threshold = resolve_jaccard_threshold(jaccard_threshold)

    deduped: list[dict[str, Any]] = []
    seen_norm: set[str] = set()
    exact_dupes = 0

    for raw_note in notes:
        lang = str(raw_note.get("language", ""))
        if lang not in ALLOWED_LANGUAGES:
            msg = f"Out-of-scope language '{lang}'. Allowed: {ALLOWED_LANGUAGES}"
            raise ValueError(msg)
        norm = normalize_note_text(str(raw_note["text"]))
        if norm in seen_norm:
            exact_dupes += 1
            continue
        seen_norm.add(norm)
        copied = dict(raw_note)
        copied["normalized_text"] = norm
        deduped.append(copied)

    n = len(deduped)
    if n == 0:
        return [], exact_dupes

    uf = _UnionFind(n)

    # 1. Union by template_id (synthetic) and trader_id (collected)
    by_template: dict[str, int] = {}
    by_trader: dict[str, int] = {}
    word_sets: list[set[str]] = []

    for idx, note in enumerate(deduped):
        word_sets.append(set(str(note["normalized_text"]).split()))
        tpl = note.get("template_id")
        if tpl is not None and str(tpl).strip():
            tpl_key = str(tpl).strip()
            if tpl_key in by_template:
                uf.union(idx, by_template[tpl_key])
            else:
                by_template[tpl_key] = idx

        trader = note.get("trader_id")
        if trader is not None and str(trader).strip():
            trader_key = str(trader).strip()
            if trader_key in by_trader:
                uf.union(idx, by_trader[trader_key])
            else:
                by_trader[trader_key] = idx

    # 2. Union every near-duplicate pair with Jaccard >= threshold
    for i in range(n):
        set_i = word_sets[i]
        len_i = len(set_i)
        for j in range(i + 1, n):
            if uf.find(i) == uf.find(j):
                continue
            set_j = word_sets[j]
            len_j = len(set_j)
            if len_i == 0 and len_j == 0:
                sim = 1.0
            else:
                # Upper bound pruning: min(|A|, |B|) / max(|A|, |B|) < threshold -> skip
                max_len = max(len_i, len_j)
                if max_len == 0 or (min(len_i, len_j) / max_len) < threshold:
                    continue
                inter = len(set_i & set_j)
                union_len = len_i + len_j - inter
                sim = inter / union_len if union_len > 0 else 0.0
            if sim >= threshold:
                uf.union(i, j)

    # Assign canonical deterministic group IDs
    root_to_gid: dict[int, str] = {}
    next_gid = 1
    for idx, note in enumerate(deduped):
        root = uf.find(idx)
        if root not in root_to_gid:
            root_to_gid[root] = f"grp_{next_gid:04d}"
            next_gid += 1
        note["group_id"] = root_to_gid[root]

    return deduped, exact_dupes


def _stratum_key(note: Mapping[str, Any]) -> str:
    return f"{note.get('source', 'unknown')}:{note.get('language', 'unknown')}"


def _split_groups_deterministic(
    notes: Sequence[dict[str, Any]],
    *,
    ratios: Mapping[str, float],
    seed: int,
) -> dict[str, list[dict[str, Any]]]:
    """Deterministic stratified-group 70/15/15 splitter preserving atomic groups."""
    groups_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for note in notes:
        groups_map[str(note["group_id"])].append(note)

    group_ids = sorted(groups_map.keys())
    if len(group_ids) < 3:
        msg = f"Need at least 3 distinct groups to split into train/val/test, got {len(group_ids)}."
        raise ValueError(msg)

    rng = random.Random(seed)  # noqa: S311 - deterministic experiment split RNG
    tie_breaker = {gid: rng.random() for gid in group_ids}

    # Try StratifiedGroupKFold when scikit-learn is installed, enough groups exist
    # to populate 20 balanced folds cleanly, and every stratum has >= 20 members.
    stratum_totals_pre = Counter(_stratum_key(n) for n in notes)
    min_stratum_size = min(stratum_totals_pre.values()) if stratum_totals_pre else 0
    if len(group_ids) >= 40 and min_stratum_size >= 20:
        try:
            from sklearn.model_selection import (  # type: ignore[import-not-found]
                StratifiedGroupKFold,
            )

            y_strata = [_stratum_key(n) for n in notes]
            g_labels = [str(n["group_id"]) for n in notes]
            n_folds = 20  # 14 train (70%) / 3 val (15%) / 3 test (15%)
            sgkf = StratifiedGroupKFold(n_splits=n_folds, shuffle=True, random_state=seed)
            fold_indices: list[list[int]] = [
                list(test_idx) for _, test_idx in sgkf.split(notes, y_strata, g_labels)
            ]
            # Assign 3 folds to val, 3 to test, 14 to train
            val_idx = [i for fold in fold_indices[:3] for i in fold]
            test_idx = [i for fold in fold_indices[3:6] for i in fold]
            train_idx = [i for fold in fold_indices[6:] for i in fold]
            if train_idx and val_idx and test_idx:
                return {
                    "train": [notes[i] for i in train_idx],
                    "val": [notes[i] for i in val_idx],
                    "test": [notes[i] for i in test_idx],
                }
        except ImportError:
            pass

    # Deterministic LPT stratified-group bin packing (works offline for any group count >= 3)
    total_notes = len(notes)
    stratum_totals = Counter(_stratum_key(n) for n in notes)

    target_global = {s: ratios[s] * total_notes for s in SPLIT_NAMES}
    target_stratum: dict[str, dict[str, float]] = {
        s: {st: ratios[s] * cnt for st, cnt in stratum_totals.items()} for s in SPLIT_NAMES
    }

    # Sort largest groups first (with seeded deterministic tie-break)
    ordered_groups = sorted(
        group_ids,
        key=lambda gid: (-len(groups_map[gid]), tie_breaker[gid]),
    )

    assigned: dict[str, list[dict[str, Any]]] = {s: [] for s in SPLIT_NAMES}
    cur_global: dict[str, int] = {s: 0 for s in SPLIT_NAMES}
    cur_stratum: dict[str, Counter[str]] = {s: Counter() for s in SPLIT_NAMES}

    for pos, gid in enumerate(ordered_groups):
        grp_notes = groups_map[gid]
        grp_size = len(grp_notes)
        grp_strata = Counter(_stratum_key(n) for n in grp_notes)
        remaining_after = len(ordered_groups) - pos - 1
        empty_splits = [s for s in SPLIT_NAMES if cur_global[s] == 0]

        # Guarantee every split receives at least one group
        candidate_splits = (
            empty_splits if len(empty_splits) > remaining_after else list(SPLIT_NAMES)
        )

        best_split = candidate_splits[0]
        best_cost = float("inf")
        for split_name in candidate_splits:
            # Evaluate global and per-stratum normalised squared error if group joins split_name
            new_global = cur_global[split_name] + grp_size
            global_err = (
                (new_global - target_global[split_name]) / max(1.0, target_global[split_name])
            ) ** 2

            stratum_err = 0.0
            for st, st_cnt in grp_strata.items():
                t_val = target_stratum[split_name].get(st, 0.0)
                new_st = cur_stratum[split_name][st] + st_cnt
                stratum_err += ((new_st - t_val) / max(1.0, t_val)) ** 2

            # Slightly prefer filling under-target splits first
            over_penalty = 0.25 if new_global > target_global[split_name] else 0.0
            cost = 2.0 * global_err + stratum_err + over_penalty
            if cost < best_cost:
                best_cost = cost
                best_split = split_name

        assigned[best_split].extend(grp_notes)
        cur_global[best_split] += grp_size
        cur_stratum[best_split].update(grp_strata)

    return assigned


def assert_no_split_leakage(
    splits: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    jaccard_threshold: float | None = None,
) -> None:
    """Hard leakage guard across ``train``, ``val``, and ``test`` splits (E06-S4).

    Asserts:
    1. Zero normalised text overlap between any two splits (especially test vs train/val).
    2. Zero ``group_id`` overlap across splits.
    3. Zero non-null ``template_id`` or ``trader_id`` overlap across splits.
    4. Zero near-duplicate pair with ``Jaccard >= jaccard_threshold`` across splits.
    """
    threshold = resolve_jaccard_threshold(jaccard_threshold)

    norm_by_split: dict[str, set[str]] = {}
    groups_by_split: dict[str, set[str]] = {}
    templates_by_split: dict[str, set[str]] = {}
    traders_by_split: dict[str, set[str]] = {}
    wordsets_by_split: dict[str, list[tuple[str, set[str]]]] = {}

    for split_name in SPLIT_NAMES:
        items = splits.get(split_name, [])
        norms: set[str] = set()
        gids: set[str] = set()
        tpls: set[str] = set()
        traders: set[str] = set()
        wsets: list[tuple[str, set[str]]] = []

        for item in items:
            norm = str(item.get("normalized_text") or normalize_note_text(str(item["text"])))
            norms.add(norm)
            wsets.append((str(item.get("note_id", norm[:20])), set(norm.split())))
            if item.get("group_id") is not None:
                gids.add(str(item["group_id"]))
            if item.get("template_id") is not None and str(item["template_id"]).strip():
                tpls.add(str(item["template_id"]).strip())
            if item.get("trader_id") is not None and str(item["trader_id"]).strip():
                traders.add(str(item["trader_id"]).strip())

        norm_by_split[split_name] = norms
        groups_by_split[split_name] = gids
        templates_by_split[split_name] = tpls
        traders_by_split[split_name] = traders
        wordsets_by_split[split_name] = wsets

    pairs = (("train", "val"), ("train", "test"), ("val", "test"))
    for s_a, s_b in pairs:
        overlap_norm = norm_by_split[s_a] & norm_by_split[s_b]
        if overlap_norm:
            msg = f"Normalised text leakage between {s_a} and {s_b}: {len(overlap_norm)} notes."
            raise SplitLeakageError(msg)

        overlap_gid = groups_by_split[s_a] & groups_by_split[s_b]
        if overlap_gid:
            msg = f"Group ID leakage between {s_a} and {s_b}: {sorted(overlap_gid)[:5]}"
            raise SplitLeakageError(msg)

        overlap_tpl = templates_by_split[s_a] & templates_by_split[s_b]
        if overlap_tpl:
            msg = f"template_id leakage between {s_a} and {s_b}: {sorted(overlap_tpl)[:5]}"
            raise SplitLeakageError(msg)

        overlap_trader = traders_by_split[s_a] & traders_by_split[s_b]
        if overlap_trader:
            msg = f"trader_id leakage between {s_a} and {s_b}: {sorted(overlap_trader)[:5]}"
            raise SplitLeakageError(msg)

        for id_a, set_a in wordsets_by_split[s_a]:
            len_a = len(set_a)
            for id_b, set_b in wordsets_by_split[s_b]:
                len_b = len(set_b)
                max_len = max(len_a, len_b)
                if max_len == 0:
                    sim = 1.0
                elif (min(len_a, len_b) / max_len) < threshold:
                    continue
                else:
                    inter = len(set_a & set_b)
                    sim = inter / (len_a + len_b - inter)
                if sim >= threshold:
                    msg = (
                        f"Near-duplicate leakage (Jaccard={sim:.3f} >= {threshold}) "
                        f"between {s_a}:{id_a} and {s_b}:{id_b}."
                    )
                    raise SplitLeakageError(msg)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def split_notes_dataset(
    notes: Sequence[Mapping[str, Any]],
    *,
    seed: int | None = None,
    jaccard_threshold: float | None = None,
    ratios: Mapping[str, float] = DEFAULT_SPLIT_RATIOS,
    output_dir: Path | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Normalise, dedupe, group (Jaccard >= 0.8 + template + trader), and split 70/15/15.

    Runs hard zero-leakage assertions and optionally writes ``train.jsonl``,
    ``val.jsonl``, ``test.jsonl``, and ``MANIFEST.json`` under ``output_dir``.
    """
    resolved_seed = resolve_seed(seed)
    threshold = resolve_jaccard_threshold(jaccard_threshold)

    total_ratio = sum(float(ratios[s]) for s in SPLIT_NAMES)
    if abs(total_ratio - 1.0) > 1e-6:
        msg = f"Split ratios must sum to 1.0, got {total_ratio:.6f}."
        raise ValueError(msg)

    grouped_notes, exact_dupes = deduplicate_and_group_notes(notes, jaccard_threshold=threshold)
    splits = _split_groups_deterministic(grouped_notes, ratios=ratios, seed=resolved_seed)
    assert_no_split_leakage(splits, jaccard_threshold=threshold)

    counts_by_split = {s: len(splits[s]) for s in SPLIT_NAMES}
    counts_by_source = dict(
        sorted(Counter(str(n.get("source", "unknown")) for n in grouped_notes).items())
    )
    counts_by_language = dict(
        sorted(Counter(str(n.get("language", "unknown")) for n in grouped_notes).items())
    )

    breakdown: dict[str, dict[str, int]] = {}
    for s in SPLIT_NAMES:
        breakdown[s] = dict(sorted(Counter(_stratum_key(n) for n in splits[s]).items()))

    num_groups = len({str(n["group_id"]) for n in grouped_notes})

    file_hashes: dict[str, str] = {}
    if output_dir is not None:
        out = output_dir.expanduser().resolve()
        out.mkdir(parents=True, exist_ok=True)
        for s in SPLIT_NAMES:
            split_path = write_notes_jsonl(splits[s], out / f"{s}.jsonl")
            file_hashes[f"{s}.jsonl"] = _sha256_file(split_path)

    manifest: dict[str, Any] = {
        "seed": resolved_seed,
        "jaccard_threshold": threshold,
        "ratios": {s: float(ratios[s]) for s in SPLIT_NAMES},
        "total_input_notes": len(notes),
        "exact_duplicates_removed": exact_dupes,
        "total_deduped_notes": len(grouped_notes),
        "num_groups": num_groups,
        "counts_by_split": counts_by_split,
        "counts_by_source": counts_by_source,
        "counts_by_language": counts_by_language,
        "counts_by_split_source_language": breakdown,
        "sha256": file_hashes,
        "leakage_checks_passed": True,
    }

    if output_dir is not None:
        manifest_path = output_dir.expanduser().resolve() / "MANIFEST.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    return splits, manifest


def load_notes_jsonl(paths: Sequence[Path]) -> list[dict[str, Any]]:
    """Read one or more JSONL note files into a list of dicts."""
    loaded: list[dict[str, Any]] = []
    for path in paths:
        for line in path.expanduser().resolve().read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            loaded.append(json.loads(stripped))
    return loaded


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Normalise, dedupe, group (Jaccard >= 0.8, template_id, trader_id), "
            "and split retail notes 70/15/15 with leakage assertions (E06-S4)."
        )
    )
    parser.add_argument(
        "--inputs",
        type=Path,
        nargs="+",
        required=True,
        help="Input JSONL file(s) of synthetic and/or anonymised collected notes.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Output directory for train.jsonl, val.jsonl, test.jsonl, and MANIFEST.json.",
    )
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--jaccard-threshold", type=float, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.notes.split_dataset``."""
    args = _build_parser().parse_args(argv)
    notes = load_notes_jsonl(args.inputs)
    _, manifest = split_notes_dataset(
        notes,
        seed=args.seed,
        jaccard_threshold=args.jaccard_threshold,
        output_dir=args.output_dir,
    )
    print(
        f"Split complete (seed={manifest['seed']}, jaccard>={manifest['jaccard_threshold']}): "
        f"{manifest['counts_by_split']} across {manifest['num_groups']} groups "
        f"(dupes removed={manifest['exact_duplicates_removed']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
