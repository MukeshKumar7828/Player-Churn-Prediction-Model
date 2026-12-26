"""Leakage checks: each passes on correct code and fails on a deliberately leaky variant."""

import dataclasses
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from churn.cli import main
from churn.config import load_config, settings_from_dict
from churn.features import build_feature_table, compute_features, feature_columns
from churn.ingest import open_store, read_quality
from churn.labels import label_rows
from churn.leakage import (
    CheckResult,
    check_finite,
    check_future_mutation,
    check_label_isolation,
    check_sensitivity,
    check_shuffled_labels,
    check_suspicious_features,
    check_unique_key,
    mutate_events,
)
from helpers import make_config

SETTINGS = settings_from_dict({"simulate": True})


# ---- per-build checks --------------------------------------------------------------------------


def test_check_result_is_frozen():
    result = CheckResult("x", True, "")
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.passed = False


def _keys(players):
    return pd.DataFrame({"player_hash": players, "cutoff": [date(2026, 2, 1)] * len(players)})


def test_unique_key():
    assert check_unique_key(_keys(["a", "b"])).passed
    result = check_unique_key(_keys(["a", "a", "b", "b"]))
    assert not result.passed
    assert result.detail == "2 duplicate (player, cutoff) keys"


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_finite_names_first_bad_feature(bad):
    table = pd.DataFrame({"events_7d": [1.0, 2.0], "gap_max_28d": [bad, bad]})
    result = check_finite(table, ("events_7d", "gap_max_28d"))
    assert not result.passed
    assert result.detail == "feature 'gap_max_28d' has 2 non-finite values"


def test_finite_allows_null_only_in_nullable_features():
    table = pd.DataFrame({"mean_duration_28d": [np.nan, 1.0], "win_rate_28d": [0.5, np.nan]})
    assert check_finite(table, tuple(table.columns)).passed
    table.loc[0, "win_rate_28d"] = np.inf
    assert not check_finite(table, tuple(table.columns)).passed


# ---- simulated store ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    config = make_config(tmp_path_factory.mktemp("leak"))
    assert main(["ingest", "--config", str(config)]) == 0
    settings = load_config(config)
    quality = read_quality(settings)
    con = open_store(settings)
    yield con, settings, feature_columns(settings, quality), quality
    con.close()


CUT = date(2026, 3, 5)


@pytest.mark.parametrize("mode", ["delete", "duplicate", "shift_later"])
def test_future_mutation_passes(store, mode):
    con, settings, columns, _ = store
    result = check_future_mutation(con, settings, columns, CUT, mode)
    assert result.passed, result.detail


def _reads_the_future(con, cutoff, settings, columns):
    out = compute_features(con, cutoff, settings, columns)
    future = con.execute(
        "SELECT player_hash, count(*) AS n FROM events "
        "WHERE event_time >= ? AND event_time < ? GROUP BY 1",
        [cutoff, cutoff + timedelta(days=14)],
    ).df()
    n = out["player_hash"].map(dict(zip(future["player_hash"], future["n"], strict=True)))
    out["events_7d"] = out["events_7d"] + n.fillna(0)
    return out


@pytest.mark.parametrize("mode", ["delete", "duplicate", "shift_later"])
def test_future_mutation_catches_a_leaky_feature(store, mode):
    con, settings, columns, _ = store
    result = check_future_mutation(con, settings, columns, CUT, mode, feature_fn=_reads_the_future)
    assert not result.passed
    assert "events_7d" in result.detail


def test_sensitivity_passes(store):
    con, settings, columns, _ = store
    assert check_sensitivity(con, settings, columns, CUT).passed


def test_sensitivity_reports_a_check_that_cannot_fail(store):
    con, settings, columns, _ = store

    def constant(con_, cutoff, settings_, columns_):
        return pd.DataFrame({"player_hash": ["x"], "events_7d": [0]})

    assert not check_sensitivity(con, settings, columns, CUT, feature_fn=constant).passed


def test_label_isolation_passes(store):
    con, settings, _, _ = store
    result = check_label_isolation(con, settings, CUT)
    assert result.passed, result.detail


def test_label_isolation_catches_labels_that_read_history(store):
    con, settings, _, _ = store

    def leaky(con_, cutoff, settings_):
        out = label_rows(con_, cutoff, settings_)
        total = con_.execute(
            "SELECT count(*) FROM events WHERE event_time < ?", [cutoff]
        ).fetchone()[0]
        out["label"] = total % 7
        return out

    assert not check_label_isolation(con, settings, CUT, label_fn=leaky).passed


def test_mutations_leave_the_original_untouched(store):
    con = store[0]
    count = "SELECT count(*) FROM events"
    before = con.execute(count).fetchone()[0]
    mutated = mutate_events(con, CUT, "delete")
    assert mutated.execute(count).fetchone()[0] < before
    assert con.execute(count).fetchone()[0] == before


def test_unknown_mutation_mode(store):
    with pytest.raises(ValueError, match="unknown mutation"):
        mutate_events(store[0], CUT, "bogus")


# ---- shuffled labels ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def split(store):
    con, settings, columns, quality = store
    table = build_feature_table(con, settings, quality).fillna(0)
    cutoffs = sorted(table["cutoff"].unique())
    train = table[table["cutoff"].isin(cutoffs[:7])]
    val = table[table["cutoff"].isin(cutoffs[-3:])]
    return train, val, list(columns)


def _scorer(columns, make_model, leaked_share=0.0):
    """Fit on the given training labels; optionally smuggle in some validation answers."""

    def fit_score(train_rows, train_labels, val_rows):
        x, y = train_rows[columns].to_numpy(float), np.asarray(train_labels)
        if leaked_share:
            stolen = val_rows.sample(frac=leaked_share, random_state=0)
            x = np.vstack([x, stolen[columns].to_numpy(float)])
            y = np.concatenate([y, stolen["label"].to_numpy()])
        model = make_model().fit(x, y)
        return model.predict_proba(val_rows[columns].to_numpy(float))[:, 1]

    return fit_score


def _nearest_neighbour():
    return KNeighborsClassifier(n_neighbors=1)


def _logistic():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


@pytest.mark.parametrize("model", [_nearest_neighbour, _logistic])
@pytest.mark.parametrize("seed", SETTINGS.seeds)
def test_shuffled_labels_passes_clean_scorers(split, model, seed):
    train, val, columns = split
    result = check_shuffled_labels(train, val, _scorer(columns, model), seed, shuffles=50)
    assert result.passed, result.detail


@pytest.mark.parametrize("model", [_nearest_neighbour, _logistic])
def test_shuffled_labels_catches_leaked_validation_answers(split, model):
    train, val, columns = split
    leaky = _scorer(columns, model, leaked_share=0.25)
    result = check_shuffled_labels(train, val, leaky, seed=0, shuffles=50)
    assert not result.passed, result.detail


def test_shuffled_labels_catches_a_scorer_that_reads_validation_labels(split):
    train, val, _ = split

    def cheat(train_rows, train_labels, val_rows):
        return val_rows["label"].to_numpy(float)

    result = check_shuffled_labels(train, val, cheat, seed=0, shuffles=50)
    assert not result.passed
    assert "ROC-AUC 1.0000" in result.detail


def test_shuffled_labels_fails_a_scorer_that_ignores_training_labels(split):
    train, val, _ = split

    def fixed(train_rows, train_labels, val_rows):
        return val_rows["days_since_last_event"].to_numpy(float)

    assert not check_shuffled_labels(train, val, fixed, seed=0, shuffles=50).passed


def test_shuffled_labels_passes_a_constant_scorer_and_reports_pr_auc(split):
    train, val, _ = split

    def constant(train_rows, train_labels, val_rows):
        return np.zeros(len(val_rows))

    result = check_shuffled_labels(train, val, constant, seed=0, shuffles=50)
    assert result.passed
    base = val["label"].mean()
    assert f"mean PR-AUC {base:.4f} (base rate {base:.4f})" in result.detail


def test_shuffled_labels_draws_seeded_shuffles_of_a_copy(split):
    train, val, _ = split
    original = train["label"].to_numpy().copy()

    def record(seed):
        seen = []

        def spy(train_rows, train_labels, val_rows):
            assert "label" not in train_rows
            seen.append(np.array(train_labels))
            return np.zeros(len(val_rows))

        check_shuffled_labels(train, val, spy, seed=seed, shuffles=4)
        return seen

    first = record(1)
    assert len(first) == 4
    assert len({labels.tobytes() for labels in first}) == 4
    # balanced labellings, each followed by its flip (research R10)
    assert original.mean() != 0.5
    assert all(len(labels) == len(original) for labels in first)
    assert all(abs(labels.mean() - 0.5) < 0.01 for labels in first)
    assert np.array_equal(first[1], 1 - first[0])
    assert np.array_equal(first[3], 1 - first[2])
    assert all(np.array_equal(a, b) for a, b in zip(first, record(1), strict=True))
    assert not np.array_equal(first[0], record(2)[0])
    assert np.array_equal(train["label"].to_numpy(), original)


def test_shuffled_labels_needs_both_classes_and_two_shuffles(split):
    train, val, _ = split

    def constant(train_rows, train_labels, val_rows):
        return np.zeros(len(val_rows))

    result = check_shuffled_labels(train, val[val["label"] == 0], constant, seed=0, shuffles=50)
    assert not result.passed
    assert "both classes" in result.detail
    with pytest.raises(ValueError, match="at least 4"):
        check_shuffled_labels(train, val, constant, seed=0, shuffles=2)


# ---- suspicious features -----------------------------------------------------------------------


def _val(**features):
    label = np.array([0, 1] * 50)
    noise = np.arange(100) % 7
    data = {"player_hash": [f"p{i}" for i in range(100)], "label": label, "events_7d": noise}
    data.update({name: fn(label) for name, fn in features.items()})
    return pd.DataFrame(data)


def _settings(*entries):
    return settings_from_dict({"simulate": True, "leakage": {"reviewed_features": list(entries)}})


def test_suspicious_passes_on_ordinary_features():
    result = check_suspicious_features(_val(), ("events_7d",), SETTINGS)
    assert result.passed, result.detail


@pytest.mark.parametrize("leak", [lambda y: y, lambda y: -y])
def test_suspicious_catches_a_copied_label_in_either_direction(leak):
    val = _val(gap_max_28d=leak)
    result = check_suspicious_features(val, ("events_7d", "gap_max_28d"), SETTINGS)
    assert not result.passed
    assert result.detail == (
        "suspicious feature 'gap_max_28d' (AUC 1.000) is not in leakage.reviewed_features"
    )


def test_suspicious_passes_after_review():
    entry = {"feature": "gap_max_28d", "reason": "known", "reviewed": "2026-11-30"}
    val = _val(gap_max_28d=lambda y: y)
    result = check_suspicious_features(val, ("gap_max_28d",), _settings(entry))
    assert result.passed
    assert "gap_max_28d" in result.detail


def test_suspicious_ignores_nulls_and_single_class_columns():
    val = _val(win_rate_28d=lambda y: np.where(y == 1, np.nan, 0.5))
    assert check_suspicious_features(val, ("win_rate_28d",), SETTINGS).passed
    one_class = _val()[lambda d: d["label"] == 0]
    with_one = check_suspicious_features(one_class, ("events_7d",), SETTINGS)
    assert not with_one.passed
    assert "both classes" in with_one.detail
