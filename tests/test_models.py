"""Model modules and training (feature 004, FR-001 to FR-006, SC-003)."""

import numpy as np
import pandas as pd
import pytest

from churn.config import settings_from_dict
from churn.features import Imputer
from churn.models import base, constant, gbm, logistic, rule
from churn.splits import Partitions
from churn.train import model_names, train_models

SETTINGS = settings_from_dict(
    {
        "simulate": True,
        "seeds": [0, 1],
        "models": {"boosting": {"search_size": 3, "max_iter": 30}, "mlp": {"max_epochs": 3}},
    }
)
COLUMNS = ("days_since_last_event", "events_14d", "noise")


def frame(n, seed, prefix):
    rng = np.random.default_rng(seed)
    days = rng.uniform(0, 28, n)
    events = rng.poisson(np.maximum(0.2, 10 - days / 3))
    label = (rng.uniform(size=n) < 1 / (1 + np.exp(-(days - 16) / 3))).astype(int)
    return pd.DataFrame(
        {
            "player_hash": [f"{prefix}{i:04d}" for i in range(n)],
            "cutoff": pd.Timestamp("2026-01-29").date(),
            "label": label,
            "days_since_last_event": days,
            "events_14d": events.astype(float),
            "noise": rng.normal(size=n),
        }
    )


@pytest.fixture(scope="module")
def parts():
    return Partitions(
        train=frame(600, 1, "a"),
        validation=frame(400, 2, "b"),
        test=frame(300, 3, "c"),
        heldout_test=frame(100, 4, "d"),
        columns=COLUMNS,
        imputer=Imputer(),
    )


@pytest.mark.parametrize("module", [constant, rule, logistic, gbm])
def test_probabilities_are_valid_and_repeatable(module, parts):
    a = module.fit(parts.train, parts.validation, SETTINGS, 0)
    b = module.fit(parts.train, parts.validation, SETTINGS, 0)
    p = a.predict_proba(parts.test)
    assert np.isfinite(p).all() and (p >= 0).all() and (p <= 1).all()
    assert np.array_equal(p, b.predict_proba(parts.test))
    assert np.array_equal(a.score(parts.test), b.score(parts.test))


def test_constant_predicts_train_base_rate(parts):
    p = constant.fit(parts.train, parts.validation, SETTINGS, 0).predict_proba(parts.test)
    assert np.allclose(p, parts.train.label.mean())


def test_rule_scores_recency_and_reports_thresholds(parts):
    fitted = rule.fit(parts.train, parts.validation, SETTINGS, 0)
    assert np.array_equal(fitted.score(parts.test), parts.test.days_since_last_event)
    days = parts.validation.days_since_last_event.to_numpy()
    assert fitted.info["top_decile_threshold"] == pytest.approx(np.sort(days)[::-1][39])
    y = parts.validation.label.to_numpy()

    def f1(t):
        hit = (days >= t) & (y == 1)
        return 2 * hit.sum() / ((days >= t).sum() + y.sum())

    assert f1(fitted.info["best_f1_threshold"]) == pytest.approx(max(f1(t) for t in days))


def test_logistic_scaling_uses_train_only_and_c_from_config(parts):
    fitted = logistic.fit(parts.train, parts.validation, SETTINGS, 0)
    assert fitted.info["scaler_mean"] == pytest.approx(parts.train[list(COLUMNS)].mean().tolist())
    assert fitted.info["c"] in SETTINGS.models.logistic.c_values


def test_calibration_never_reverses_the_order():
    rng = np.random.default_rng(0)
    val = frame(400, 5, "v")
    score = np.where(val.label == 1, 0.0, 1.0) + rng.normal(0, 0.3, len(val))  # anti-predictive
    calibrator, info = base.calibrate(val, score, seed=0, folds=5)
    assert info["method"] == "isotonic"
    grid = np.linspace(score.min(), score.max(), 50)
    assert (np.diff(calibrator(grid)) >= 0).all()


def test_calibration_folds_keep_a_player_together():
    folds = base.player_folds(["x", "y", "x", "z", "x"], seed=0, folds=5)
    assert folds[0] == folds[2] == folds[4]


def test_boosting_search_is_fixed_size_without_random_holdout(parts):
    fitted = gbm.fit(parts.train, parts.validation, SETTINGS, 0)
    assert fitted.info["trials"] == 3
    assert fitted.info["early_stopping"] is False
    assert 1 <= fitted.info["iterations"] <= 30
    assert len(set(map(tuple, (s.values() for s in gbm.draw_settings(SETTINGS, 0))))) == 3


def test_model_names_follow_the_mlp_switch():
    assert model_names(SETTINGS) == ("constant", "rule", "logistic", "boosting", "mlp")


def test_test_labels_do_not_change_choices(parts):
    flipped = Partitions(
        train=parts.train,
        validation=parts.validation,
        test=parts.test.assign(label=1 - parts.test.label),
        heldout_test=parts.heldout_test.assign(label=1 - parts.heldout_test.label),
        columns=parts.columns,
        imputer=parts.imputer,
    )
    a, info_a = train_models(parts, SETTINGS)
    b, info_b = train_models(flipped, SETTINGS)
    assert info_a == info_b
    for key in a:
        pd.testing.assert_frame_equal(
            a[key][["score", "probability"]], b[key][["score", "probability"]]
        )
