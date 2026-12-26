"""Paired player bootstrap, result tables and the train/evaluate commands (feature 004)."""

import json

import numpy as np
import pandas as pd

from churn.cli import main
from churn.config import settings_from_dict
from churn.evaluate import evaluate_group, row_weights, verdict
from helpers import make_config

SETTINGS = settings_from_dict({"simulate": True, "bootstrap": {"resamples": 100}})


def predictions(n_players=200, seed=0, noise=0.2):
    rng = np.random.default_rng(seed)
    base = pd.DataFrame(
        {
            "player_hash": np.repeat([f"p{i:04d}" for i in range(n_players)], 2),
            "cutoff": np.tile(["2026-04-09", "2026-04-16"], n_players),
            "label": rng.integers(0, 2, 2 * n_players),
        }
    )
    good = np.clip(base.label * 0.6 + 0.2 + rng.normal(0, noise, len(base)), 0, 1)
    bad = rng.uniform(size=len(base))
    return {
        ("rule", 0): base.assign(score=bad, probability=bad),
        ("logistic", 0): base.assign(score=good, probability=good),
    }


def test_a_players_rows_move_together():
    index = np.array([0, 0, 1, 2, 2])
    w = row_weights(index, resamples=20, seed=0)
    assert w.shape == (20, 5)
    assert np.array_equal(w[:, 0], w[:, 1]) and np.array_equal(w[:, 3], w[:, 4])
    assert (w[:, [0, 2, 3]].sum(axis=1) == 3).all()


def test_same_seed_gives_same_results():
    a = evaluate_group("test", predictions(), SETTINGS)
    b = evaluate_group("test", predictions(), SETTINGS)
    assert a[0] == b[0] and a[1] == b[1]


def test_rows_carry_interval_base_rate_and_counts():
    rows, comparisons, detail = evaluate_group("test", predictions(), SETTINGS)
    row = next(r for r in rows if r["model"] == "logistic" and r["metric"] == "pr_auc")
    assert row["ci_low"] <= row["value"] <= row["ci_high"]
    assert (row["rows"], row["players"]) == (400, 200)
    assert 0 < row["base_rate"] < 1
    assert row["note"] == "segment under 500 rows"
    assert detail["skipped_resamples"] == 0


def test_too_few_players_gives_no_interval():
    rows, comparisons, _ = evaluate_group("test", predictions(n_players=9), SETTINGS)
    assert all(r["ci_low"] is None and "fewer than 10 players" in r["note"] for r in rows)
    assert all(c["verdict"] == "no clear difference" for c in comparisons)


def test_paired_comparison_and_lower_is_better():
    _, comparisons, _ = evaluate_group("test", predictions(), SETTINGS)
    by_metric = {c["metric"]: c for c in comparisons}
    assert by_metric["pr_auc"]["model_a"] == "rule"
    assert by_metric["pr_auc"]["verdict"] == "b better"
    assert by_metric["brier"]["verdict"] == "b better"
    same = predictions()
    same[("logistic", 0)] = same[("rule", 0)]
    _, comparisons, _ = evaluate_group("test", same, SETTINGS)
    assert {c["verdict"] for c in comparisons} == {"no clear difference"}
    assert {c["difference"] for c in comparisons} == {0.0}


def test_verdict():
    assert verdict("pr_auc", 0.1, 0.2) == "a better"
    assert verdict("pr_auc", -0.2, -0.1) == "b better"
    assert verdict("brier", 0.1, 0.2) == "b better"
    assert verdict("pr_auc", -0.1, 0.1) == "no clear difference"
    assert verdict("pr_auc", None, None) == "no clear difference"


def test_train_then_evaluate_on_the_small_run(tmp_path, capsys):
    config = str(make_config(tmp_path))
    assert main(["train", "--config", config]) == 2  # nothing built yet
    for step in ("ingest", "build", "split", "check", "train", "evaluate"):
        assert main([step, "--config", config]) == 0, step
    assert "SIMULATED DATA" in capsys.readouterr().out
    reports = tmp_path / "reports"
    results = pd.read_csv(reports / "results.csv")
    assert list(results.columns) == [
        "model", "group", "metric", "value", "ci_low", "ci_high",
        "seed_min", "seed_max", "base_rate", "rows", "players", "note",
    ]  # fmt: skip
    assert set(results.group) == {"test", "heldout_test"}
    assert set(results.model) == {"constant", "rule", "logistic", "boosting", "mlp"}
    first = (reports / "results.csv").read_bytes()
    detail = json.loads((reports / "evaluation.json").read_text(encoding="utf-8"))
    assert detail["data_origin"] == "simulated" and detail["network"] == "included"
    assert (reports / "run_train.json").is_file()
    assert main(["train", "--config", config]) == 0
    assert main(["evaluate", "--config", config]) == 0
    assert (reports / "results.csv").read_bytes() == first

    # a changed split setting makes the splits stale
    make_config(tmp_path, split={"val_cutoffs": 3})
    assert main(["train", "--config", config]) == 2
    make_config(tmp_path, seeds=[0])
    assert main(["evaluate", "--config", config]) == 2  # predictions are stale
