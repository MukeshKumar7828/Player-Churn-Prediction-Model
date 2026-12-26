"""Gradient boosting with a fixed random search; iterations chosen on validation (research R1).

The library's early stopping holds out random rows, which the constitution forbids, so it is off.
"""

from __future__ import annotations

from itertools import product
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score

from .base import Fitted, calibrated, features


def draw_settings(config: Any, seed: int) -> list[dict[str, Any]]:
    """`search_size` distinct settings drawn from the configured lists."""
    b = config.models.boosting
    names = ("learning_rate", "max_leaf_nodes", "min_samples_leaf", "l2_regularization")
    grid = list(product(b.learning_rate, b.max_leaf_nodes, b.min_samples_leaf, b.l2))
    chosen = np.random.default_rng(seed).choice(len(grid), size=b.search_size, replace=False)
    return [dict(zip(names, grid[i], strict=True)) for i in chosen]


def _model(params: dict[str, Any], iterations: int, seed: int) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        **params,
        max_iter=iterations,
        early_stopping=False,
        class_weight="balanced",
        random_state=seed,
    )


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, config: Any, seed: int) -> Fitted:
    b = config.models.boosting
    x, y = features(train_df), train_df["label"].to_numpy()
    x_val, y_val = features(val_df), val_df["label"].to_numpy()
    best = None
    trials = draw_settings(config, seed)
    for params in trials:
        model = _model(params, b.max_iter, seed).fit(x, y)
        for n, proba in enumerate(model.staged_predict_proba(x_val), start=1):
            if n % b.iter_step and n != b.max_iter:
                continue
            ap = average_precision_score(y_val, proba[:, 1])
            if best is None or ap > best[0]:
                best = (ap, params, n)
    _, params, iterations = best
    final = _model(params, iterations, seed).fit(x, y)

    def score(frame: pd.DataFrame) -> np.ndarray:
        return final.predict_proba(features(frame))[:, 1]

    info = {**params, "iterations": iterations, "trials": len(trials), "early_stopping": False}
    return calibrated(score, val_df, config, seed, info)
