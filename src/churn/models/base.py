"""What every model shares: the fitted-model wrapper and calibration on validation."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

META = ("player_hash", "cutoff", "label")
Scorer = Callable[[pd.DataFrame], np.ndarray]
Calibrator = Callable[[np.ndarray], np.ndarray]


def features(frame: pd.DataFrame) -> pd.DataFrame:
    """The feature columns, in the order the partitions deliver them."""
    return frame[[c for c in frame.columns if c not in META]]


@dataclass(frozen=True)
class Fitted:
    """A trained model: raw scores rank players, probabilities are calibrated."""

    score: Scorer
    calibrator: Calibrator
    info: dict[str, Any] = field(default_factory=dict)

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        """Calibrated churn probability for each row."""
        return self.calibrator(self.score(frame))


def player_folds(players: Iterable[str], seed: int, folds: int) -> np.ndarray:
    """Fold number per row from a keyed hash, so a player's rows stay together."""
    key = f"calibration-fold:{seed}".encode()
    return np.array(
        [
            int.from_bytes(hmac.new(key, p.encode(), hashlib.sha256).digest()[:8], "big") % folds
            for p in players
        ]
    )


def _isotonic(score: np.ndarray, label: np.ndarray) -> Calibrator:
    model = IsotonicRegression(y_min=0.0, y_max=1.0, increasing=True, out_of_bounds="clip")
    model.fit(score, label)
    return lambda s: np.asarray(model.predict(np.asarray(s, dtype=float)))


def _sigmoid(score: np.ndarray, label: np.ndarray) -> Calibrator | None:
    """Platt scaling; None when the slope is negative, which would reverse the order."""
    mean, scale = float(score.mean()), float(score.std()) or 1.0
    model = LogisticRegression(C=1e12, max_iter=1000)
    model.fit(((score - mean) / scale).reshape(-1, 1), label)
    if model.coef_[0, 0] < 0:
        return None
    return lambda s: model.predict_proba(((np.asarray(s) - mean) / scale).reshape(-1, 1))[:, 1]


def calibrate(
    val_df: pd.DataFrame, score: np.ndarray, seed: int, folds: int
) -> tuple[Calibrator, dict[str, Any]]:
    """Pick isotonic or sigmoid by out-of-fold Brier on validation, then refit on all of it."""
    score = np.asarray(score, dtype=float)
    label = val_df["label"].to_numpy()
    fold = player_folds(val_df["player_hash"], seed, folds)
    briers = {}
    for name, make in (("isotonic", _isotonic), ("sigmoid", _sigmoid)):
        errors = np.zeros(len(label))
        for k in np.unique(fold):
            out, rest = fold == k, fold != k
            fitted = make(score[rest], label[rest])
            if fitted is None:
                break
            errors[out] = (fitted(score[out]) - label[out]) ** 2
        else:
            briers[name] = float(errors.mean())
    method = min(briers, key=briers.get)
    final = {"isotonic": _isotonic, "sigmoid": _sigmoid}[method](score, label)
    if final is None:  # the slope turned negative on the full set
        method, final = "isotonic", _isotonic(score, label)
    return final, {"method": method, "fold_brier": {k: round(v, 6) for k, v in briers.items()}}


def calibrated(
    score: Scorer, val_df: pd.DataFrame, config: Any, seed: int, info: dict[str, Any]
) -> Fitted:
    """Wrap a scorer with its validation calibration."""
    calibrator, detail = calibrate(val_df, score(val_df), seed, config.eval.calibration_folds)
    return Fitted(score, calibrator, {**info, "calibration": detail})
