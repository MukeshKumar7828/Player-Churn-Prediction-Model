"""Fail the build if a tracked file is over 5 MB or under data/ (except data/README.md)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

LIMIT_BYTES = 5 * 1024 * 1024
ALLOWED_DATA_FILES = {"data/README.md"}


def violations(paths: Iterable[str], size_of: Callable[[str], int]) -> list[str]:
    """Human-readable problems among the tracked paths."""
    problems = []
    for path in paths:
        norm = path.replace("\\", "/")
        if norm.startswith("data/") and norm not in ALLOWED_DATA_FILES:
            problems.append(f"{norm}: tracked files under data/ are not allowed")
        elif size_of(path) > LIMIT_BYTES:
            problems.append(f"{norm}: larger than {LIMIT_BYTES // (1024 * 1024)} MB")
    return problems


def main() -> int:
    listed = subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    problems = violations(listed, lambda p: Path(p).stat().st_size if Path(p).is_file() else 0)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
