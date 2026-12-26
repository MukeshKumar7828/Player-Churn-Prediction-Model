"""Recency rule: the longer since the last event, the higher the churn risk."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .base import Fitted, calibrated

FEATURE = "days_since_last_event"


def thresholds(days: np.ndarray, label: np.ndarray) -> dict[str, float]:
    """Alert when days >= threshold: the best-F1 cut and the top-10% cut."""
    order = np.argsort(-days, kind="stable")
    ranked, hits = days[order], np.cumsum(label[order])
    ends = np.flatnonzero(np.r_[ranked[1:] != ranked[:-1], True])
    f1 = 2 * hits[ends] / (ends + 1 + label.sum())
    return {
        "best_f1_threshold": float(ranked[ends][int(np.argmax(f1))]),
        "top_decile_threshold": float(ranked[math.ceil(0.1 * len(days) - 1e-9) - 1]),
    }


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, config: Any, seed: int) -> Fitted:
    def score(frame: pd.DataFrame) -> np.ndarray:
        return frame[FEATURE].to_numpy(dtype=float)

    info = thresholds(score(val_df), val_df["label"].to_numpy())
    return calibrated(score, val_df, config, seed, info)
