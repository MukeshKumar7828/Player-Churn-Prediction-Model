"""The neural network: repeatable within tolerance, early stopping, and the off switch (FR-009)."""

import numpy as np
import pytest

from churn.config import settings_from_dict
from churn.models import mlp
from churn.train import model_names
from test_models import COLUMNS, frame


def settings(**mlp_settings):
    return settings_from_dict(
        {"simulate": True, "models": {"mlp": {"enabled": True, **mlp_settings}}}
    )


@pytest.fixture(scope="module")
def data():
    return frame(600, 1, "a"), frame(400, 2, "b"), frame(300, 3, "c")


def test_same_seed_repeats_within_tolerance(data):
    train, val, test = data
    s = settings(max_epochs=5)
    a, b = mlp.fit(train, val, s, 0), mlp.fit(train, val, s, 0)
    assert np.abs(a.predict_proba(test) - b.predict_proba(test)).max() < 0.001
    assert not np.array_equal(a.score(test), mlp.fit(train, val, s, 1).score(test))


def test_stops_after_patience_and_keeps_the_best_epoch(data):
    train, val, _ = data
    fitted = mlp.fit(train, val, settings(max_epochs=80, patience=3, learning_rate=0.05), 0)
    info = fitted.info
    assert info["epochs_run"] < 80
    assert info["epochs_run"] - info["best_epoch"] == 3
    from sklearn.metrics import average_precision_score

    assert average_precision_score(val.label, fitted.score(val)) == pytest.approx(
        info["best_validation_pr_auc"], abs=1e-6
    )
    assert info["scaler_mean"] == pytest.approx(train[list(COLUMNS)].mean().tolist())


def test_switch_controls_the_network():
    assert "mlp" in model_names(settings())
    assert "mlp" not in model_names(
        settings_from_dict({"simulate": True, "models": {"mlp": {"enabled": False}}})
    )
