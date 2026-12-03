"""CLI helper to validate seeded datasets and prepare BugsInPy real-world cases."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hypocode.config import find_repo_root
from hypocode.evaluation.datasets import prepare_all_datasets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate HypoCode seeded bugs and prepare BugsInPy real-world benchmark cases."
    )
    parser.add_argument(
        "--datasets-dir",
        type=Path,
        default=find_repo_root() / "datasets",
        help="Path to datasets directory (default: <repo_root>/datasets).",
    )
    parser.add_argument(
        "--skip-real-world",
        action="store_true",
        help="Only validate the 15 seeded bugs without fetching external BugsInPy commits.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=90.0,
        help="Per-command timeout in seconds (default: 90).",
    )
    args = parser.parse_args(argv)

    summary = prepare_all_datasets(
        datasets_dir=args.datasets_dir,
        python_executable=sys.executable,
        include_real_world=not args.skip_real_world,
        verify_seeded_patches=True,
        timeout_seconds=args.timeout,
    )
    print(json.dumps(summary, indent=2))
    if summary["seeded_prepared"] != summary["seeded_total"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
