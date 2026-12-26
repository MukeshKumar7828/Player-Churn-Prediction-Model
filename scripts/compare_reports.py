"""Compare the result tables of another run with the committed ones (fresh-clone test)."""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

TOLERANCE = 0.001
TABLES = {
    "results.csv": ("model", "group", "metric"),
    "comparisons.csv": ("group", "metric", "model_a", "model_b"),
}


def _rows(path: Path, keys: tuple[str, ...]) -> dict[tuple[str, ...], dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return {tuple(row[k] for k in keys): row for row in csv.DictReader(handle)}


def _same(a: str, b: str) -> bool:
    try:
        return math.isclose(float(a), float(b), abs_tol=TOLERANCE, rel_tol=0)
    except ValueError:
        return a == b


def differences(expected: Path, other: Path) -> list[str]:
    """Human-readable differences between two reports directories."""
    found = []
    for name, keys in TABLES.items():
        a, b = _rows(expected / name, keys), _rows(other / name, keys)
        found += [f"{name}: {k} is in only one run" for k in set(a) ^ set(b)]
        for key in sorted(set(a) & set(b)):
            found += [
                f"{name}: {key} {column}: {a[key][column]} != {b[key][column]}"
                for column in a[key]
                if not _same(a[key][column], b[key][column])
            ]
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: compare_reports.py OTHER_REPORTS_DIR", file=sys.stderr)
        return 2
    found = differences(Path(__file__).resolve().parents[1] / "reports", Path(argv[0]))
    for line in found:
        print(line)
    print("results match" if not found else f"{len(found)} differences")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
