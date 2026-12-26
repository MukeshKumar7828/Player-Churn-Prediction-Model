"""The floor every model must beat: everyone gets the training base rate."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Fitted


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, config: Any, seed: int) -> Fitted:
    rate = float(train_df["label"].mean())
    return Fitted(
        score=lambda frame: np.full(len(frame), rate),
        calibrator=lambda s: np.asarray(s, dtype=float),
        info={"train_base_rate": round(rate, 6)},
    )
