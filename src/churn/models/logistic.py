"""Logistic regression with L2; the penalty strength is chosen on validation PR-AUC."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import StandardScaler

from .base import Fitted, calibrated, features


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, config: Any, seed: int) -> Fitted:
    scaler = StandardScaler().fit(features(train_df))
    x, y = scaler.transform(features(train_df)), train_df["label"].to_numpy()
    x_val, y_val = scaler.transform(features(val_df)), val_df["label"].to_numpy()
    best = None
    for c in config.models.logistic.c_values:
        model = LogisticRegression(C=c, class_weight="balanced", max_iter=1000).fit(x, y)
        ap = average_precision_score(y_val, model.predict_proba(x_val)[:, 1])
        if best is None or ap > best[0]:
            best = (ap, c, model)
    _, c, model = best

    def score(frame: pd.DataFrame) -> np.ndarray:
        return model.predict_proba(scaler.transform(features(frame)))[:, 1]

    info = {"c": c, "scaler_mean": [float(v) for v in scaler.mean_]}
    return calibrated(score, val_df, config, seed, info)
