"""Run records written by every command (constitution Principle V)."""

import json
import time

from churn.config import load_config
from churn.runinfo import write_run_info
from helpers import make_config


def test_run_record_fields(tmp_path):
    config = make_config(tmp_path)
    settings = load_config(config)
    quality = {"data_hash": "abc123", "data_origin": "simulated"}
    path = write_run_info("split", settings, config, quality, time.perf_counter())
    text = path.read_text(encoding="utf-8")
    record = json.loads(text)
    assert path.name == "run_split.json"
    assert text.endswith("\n") and list(record) == sorted(record)
    assert set(record) == {
        "config",
        "config_path",
        "data_hash",
        "data_origin",
        "git_commit",
        "seeds",
        "step",
        "versions",
        "wall_clock_s",
    }
    assert record["data_hash"] == "abc123"
    assert record["config"]["split"]["gap_days"] == 14
    assert record["wall_clock_s"] >= 0
    assert {"python", "duckdb", "pandas", "numpy", "pyyaml", "scikit-learn", "scipy"} <= set(
        record["versions"]
    )
    assert isinstance(record["git_commit"], str) and record["git_commit"]


def test_run_record_outside_git(tmp_path, monkeypatch):
    from churn import runinfo

    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(runinfo.subprocess, "run", no_git)
    config = make_config(tmp_path)
    path = write_run_info("build", load_config(config), config, {}, time.perf_counter())
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["git_commit"] == "unknown"
    assert record["data_hash"] is None
