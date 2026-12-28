"""CLI entry point for ``python -m pipelines.report`` (E14-S1)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from pipelines.report import build_report


def _default_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "Makefile").is_file() and (parent / "services").is_dir():
            return parent
    return Path.cwd()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate Chapter 4 Markdown, CSV, LaTeX, and pure-SVG artefacts "
            "from saved experiment outputs (E14-S1, thesis Section 3.7.5)."
        )
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=None,
        help="Input reports directory (default: <repo_root>/reports).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for generated tables & figures (default: <reports-dir>/out).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m pipelines.report``."""
    args = _build_parser().parse_args(argv)
    reports_dir = (
        args.reports_dir.expanduser().resolve()
        if args.reports_dir is not None
        else (_default_repo_root() / "reports").resolve()
    )
    out_dir = (
        args.out_dir.expanduser().resolve()
        if args.out_dir is not None
        else (reports_dir / "out").resolve()
    )

    manifest = build_report(reports_dir, out_dir)
    statuses = ", ".join(
        f"{name}={info['status']}" for name, info in manifest["sections"].items()
    )
    print(f"Chapter 4 report built -> {manifest['summary_path']} ({statuses})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
