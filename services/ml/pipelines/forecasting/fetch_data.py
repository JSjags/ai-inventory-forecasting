"""Download Corporacion Favorita raw files and write SHA-256 manifests.

Implements E04-S1 (docs/tasks/E04-favorita-baseline.md, thesis Section 3.5.1,
ADR-014). Run as ``python -m pipelines.forecasting.fetch_data``.

Optional dependency ``kaggle`` is imported lazily inside ``download_favorita``
so this module can be imported and ``write_manifest`` tested with base
dependencies only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

FAVORITA_COMPETITION = "favorita-grocery-sales-forecasting"

EXPECTED_RAW_FILES: tuple[str, ...] = (
    "train.csv",
    "stores.csv",
    "items.csv",
    "transactions.csv",
    "oil.csv",
    "holidays_events.csv",
)

MANIFEST_FILENAME = "MANIFEST.json"
_HASH_CHUNK_BYTES = 1024 * 1024


def resolve_data_dir(data_dir: Path | None = None) -> Path:
    """Resolve the ML data directory from argument, ``DATA_DIR`` env var, or repo default."""
    if data_dir is not None:
        return data_dir.expanduser().resolve()
    env_dir = os.environ.get("DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    # services/ml/pipelines/forecasting/fetch_data.py -> services/ml/data
    return Path(__file__).resolve().parents[2] / "data"


def has_kaggle_credentials(
    kaggle_json_path: Path | None = None,
    access_token_path: Path | None = None,
) -> bool:
    """Return True if Kaggle creds exist in env vars, access_token, or kaggle.json."""
    if os.environ.get("KAGGLE_API_TOKEN", "").strip():
        return True

    token_path = (
        access_token_path
        if access_token_path is not None
        else Path.home() / ".kaggle" / "access_token"
    )
    if token_path.is_file():
        try:
            if token_path.read_text(encoding="utf-8").strip():
                return True
        except OSError:
            pass

    username = os.environ.get("KAGGLE_USERNAME", "").strip()
    key = os.environ.get("KAGGLE_KEY", "").strip()
    if username and key:
        return True

    config_path = (
        kaggle_json_path
        if kaggle_json_path is not None
        else Path.home() / ".kaggle" / "kaggle.json"
    )
    if not config_path.is_file():
        return False

    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False

    return bool(
        isinstance(payload, dict)
        and str(payload.get("username", "")).strip()
        and str(payload.get("key", "")).strip()
    )


def sha256_file(path: Path, chunk_size: int = _HASH_CHUNK_BYTES) -> str:
    """Compute the SHA-256 hex digest of a file without loading it all into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(
    raw_dir: Path,
    manifest_path: Path | None = None,
    *,
    competition: str = FAVORITA_COMPETITION,
) -> dict[str, Any]:
    """Scan ``raw_dir`` and write deterministic SHA-256 checksums to ``MANIFEST.json``.

    Implements E04-S1 data provenance tracking (TR10). Excludes hidden files
    (such as ``.gitkeep``) and the manifest file itself.
    """
    target_dir = raw_dir.resolve()
    if not target_dir.is_dir():
        msg = f"Raw data directory does not exist: {target_dir}"
        raise FileNotFoundError(msg)

    out_path = (
        manifest_path.resolve() if manifest_path is not None else target_dir / MANIFEST_FILENAME
    )

    files_record: dict[str, dict[str, Any]] = {}
    aggregate = hashlib.sha256()

    candidates = sorted(
        (
            p
            for p in target_dir.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.resolve() != out_path
        ),
        key=lambda p: p.name,
    )

    for file_path in candidates:
        file_hash = sha256_file(file_path)
        files_record[file_path.name] = {
            "sha256": file_hash,
            "size_bytes": file_path.stat().st_size,
        }
        aggregate.update(f"{file_path.name}:{file_hash}\n".encode())

    manifest: dict[str, Any] = {
        "competition": competition,
        "file_count": len(files_record),
        "dataset_sha256": aggregate.hexdigest(),
        "files": files_record,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> list[Path]:
    """Extract a zip archive into ``dest_dir`` while guarding against path traversal."""
    extracted: list[Path] = []
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            member_target = (dest_resolved / member.filename).resolve()
            if not str(member_target).startswith(str(dest_resolved) + os.sep):
                msg = f"Refusing unsafe zip member path: {member.filename}"
                raise ValueError(msg)
            zf.extract(member, dest_resolved)
            if member_target.is_file():
                extracted.append(member_target)
    return extracted


def _extract_7z_archives(raw_dir: Path) -> None:
    """Decompress Favorita ``*.csv.7z`` archives into ``raw_dir`` using ``7zz`` or ``7z``."""
    seven_z_files = sorted(raw_dir.glob("*.7z"))
    if not seven_z_files:
        return
    seven_z_bin = shutil.which("7zz") or shutil.which("7z")
    if seven_z_bin is None:
        msg = (
            "Found .7z archives in raw data directory, but neither '7zz' nor '7z' is installed. "
            "Install sevenzip (e.g. `brew install sevenzip`) and re-run."
        )
        raise RuntimeError(msg)
    for archive in seven_z_files:
        expected_csv = raw_dir / archive.stem
        if expected_csv.is_file():
            continue
        subprocess.run(  # noqa: S603
            [seven_z_bin, "x", "-y", f"-o{raw_dir}", str(archive)],
            check=True,
        )


def download_favorita(
    raw_dir: Path,
    *,
    competition: str = FAVORITA_COMPETITION,
    unzip: bool = True,
    kaggle_json_path: Path | None = None,
) -> dict[str, Any]:
    """Download Corporacion Favorita competition files via the Kaggle API and write a manifest.

    Requires Kaggle credentials (``KAGGLE_API_TOKEN``, ``~/.kaggle/access_token``,
    ``KAGGLE_USERNAME``/``KAGGLE_KEY``, or ``~/.kaggle/kaggle.json``), accepted
    competition rules (OPEN_QUESTIONS D2), and the optional ``data`` dependency
    group (``uv sync --extra data``).
    """
    if not has_kaggle_credentials(kaggle_json_path=kaggle_json_path):
        msg = (
            "Kaggle credentials not found. Set KAGGLE_API_TOKEN / ~/.kaggle/access_token "
            "or KAGGLE_USERNAME and KAGGLE_KEY / ~/.kaggle/kaggle.json, and ensure you have "
            f"accepted the '{competition}' competition rules on Kaggle "
            "(see services/ml/data/README.md)."
        )
        raise RuntimeError(msg)

    try:
        kaggle_mod = importlib.import_module("kaggle.api.kaggle_api_extended")
    except ImportError as exc:
        msg = (
            "The optional 'kaggle' package is required to download Favorita files. "
            "Install it with: cd services/ml && uv sync --extra data"
        )
        raise RuntimeError(msg) from exc

    raw_dir.mkdir(parents=True, exist_ok=True)
    api: Any = kaggle_mod.KaggleApi()
    api.authenticate()
    api.competition_download_files(competition, path=str(raw_dir), quiet=False)

    if unzip:
        for zip_path in sorted(raw_dir.glob("*.zip")):
            _safe_extract_zip(zip_path, raw_dir)
        _extract_7z_archives(raw_dir)

    return write_manifest(raw_dir, competition=competition)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download Corporacion Favorita data into DATA_DIR/raw and write MANIFEST.json.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Base data directory (defaults to DATA_DIR env var or services/ml/data).",
    )
    parser.add_argument(
        "--competition",
        type=str,
        default=FAVORITA_COMPETITION,
        help=f"Kaggle competition slug (default: {FAVORITA_COMPETITION}).",
    )
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Skip Kaggle download and only compute MANIFEST.json for existing raw files.",
    )
    parser.add_argument(
        "--no-unzip",
        action="store_true",
        help="Keep downloaded zip archive(s) without extracting.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.forecasting.fetch_data``."""
    args = _build_parser().parse_args(argv)
    data_dir = resolve_data_dir(args.data_dir)
    raw_dir = data_dir / "raw"

    if args.manifest_only:
        manifest = write_manifest(raw_dir, competition=args.competition)
    else:
        manifest = download_favorita(
            raw_dir,
            competition=args.competition,
            unzip=not args.no_unzip,
        )

    manifest_path = raw_dir / MANIFEST_FILENAME
    print(
        f"Wrote {manifest_path} ({manifest['file_count']} files, "
        f"dataset_sha256={manifest['dataset_sha256'][:12]}...)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
