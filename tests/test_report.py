"""Figures, the ranked list and the one-command run (feature 004, FR-012 to FR-014)."""

import json

import numpy as np
import pandas as pd
import pytest

from churn import cli
from churn.errors import InputError
from churn.report import ranked_list
from helpers import make_config


def frame():
    return pd.DataFrame(
        {
            "player_hash": [f"p{i}" for i in range(10)],
            "cutoff": pd.Timestamp("2026-04-09"),
            "label": [1, 1, 0, 0, 0, 0, 0, 0, 0, 1],
            "score": np.linspace(1.0, 0.1, 10),
            "probability": np.full(10, 0.3),
        }
    )


def test_ranked_list_orders_by_raw_score_and_reports_top_rates():
    rows, rates = ranked_list(frame().sample(frac=1, random_state=0), "2026-04-09", (0.1, 0.2), 0)
    assert list(rows.player_hash[:3]) == ["p0", "p1", "p2"]
    assert rates == {0.1: 1.0, 0.2: 1.0}


def test_unknown_cutoff_is_an_input_error():
    with pytest.raises(InputError, match="no predictions for cutoff"):
        ranked_list(frame(), "2030-01-01", (0.1,), 0)


def test_all_runs_every_step_and_ranks(tmp_path, capsys):
    config = str(make_config(tmp_path))
    assert cli.main(["all", "--config", config]) == 0
    reports = tmp_path / "reports"
    for step in (*cli.PIPELINE, "all"):
        assert (reports / f"run_{step}.json").is_file(), step
    for name in ("pr_curve", "calibration", "lift"):
        assert (reports / "figures" / f"{name}.png").stat().st_size > 0, name
    capsys.readouterr()
    split = json.loads((reports / "split_report.json").read_text(encoding="utf-8"))
    day = split["splits"]["test"]["cutoffs"][0]
    assert cli.main(["rank", "--cutoff", day, "--limit", "3", "--config", config]) == 0
    out = capsys.readouterr().out
    assert "SIMULATED DATA" in out and "top 10%" in out and "top 20%" in out
    assert cli.main(["rank", "--cutoff", day, "--model", "nope", "--config", config]) == 2


def test_all_returns_the_first_failing_code(tmp_path, monkeypatch):
    seen = []

    def step(name, code):
        return lambda settings: seen.append(name) or code

    for name in cli.PIPELINE:
        monkeypatch.setitem(cli.COMMANDS, name, step(name, 3 if name == "build" else 0))
    monkeypatch.setattr(cli, "write_run_info", lambda *a: None)
    monkeypatch.setattr(cli, "read_quality", lambda s: {})
    assert cli.main(["all", "--config", str(make_config(tmp_path))]) == 3
    assert seen == ["ingest", "build"]
