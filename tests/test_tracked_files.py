"""Tests for the tracked-file check used in CI."""

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "check_tracked_files", Path(__file__).parent.parent / "scripts" / "check_tracked_files.py"
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_clean_tree_has_no_violations():
    paths = ["src/churn/cli.py", "data/README.md", "reports/.gitkeep"]
    assert module.violations(paths, lambda p: 100) == []


def test_files_under_data_are_rejected():
    problems = module.violations(["data/raw/events.csv"], lambda p: 10)
    assert len(problems) == 1 and "data/" in problems[0]


def test_large_files_are_rejected():
    problems = module.violations(["big.bin"], lambda p: 6 * 1024 * 1024)
    assert len(problems) == 1 and "5 MB" in problems[0]


def test_exactly_five_megabytes_is_allowed():
    assert module.violations(["ok.bin"], lambda p: 5 * 1024 * 1024) == []
