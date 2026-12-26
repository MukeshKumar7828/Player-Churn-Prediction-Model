"""Leakage checks on the project's own data, and the gate before evaluation (feature 005)."""

import json

from churn import cli
from helpers import make_config


def run(config, *steps):
    return [cli.main([step, "--config", config]) for step in steps]


def test_check_writes_report_and_gates_evaluation(tmp_path, capsys):
    config = str(make_config(tmp_path))
    assert run(config, "ingest", "build", "split", "train") == [0, 0, 0, 0]
    assert run(config, "evaluate") == [2]  # no leakage report yet
    assert "run 'churn check'" in capsys.readouterr().err
    assert run(config, "check", "evaluate") == [0, 0]
    report = json.loads((tmp_path / "reports" / "leakage_report.json").read_text("utf-8"))
    assert report["data_origin"] == "simulated"
    assert {c["status"] for c in report["checks"].values()} == {"passed"}
    assert set(report["checks"]) == {"shuffled_labels", "suspicious_feature"}
    assert 0.5 <= report["checks"]["suspicious_feature"]["highest_auc"] <= 1

    # a feature above the limit fails the check and blocks evaluation
    make_config(tmp_path, leakage={"suspicious_auc": 0.6})
    assert run(config, "check") == [2]
    assert "suspicious_feature" in capsys.readouterr().err
    assert run(config, "evaluate") == [2]


def test_all_checks_between_split_and_train():
    assert cli.PIPELINE == ("ingest", "build", "split", "check", "train", "evaluate")
