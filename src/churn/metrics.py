"""Ranking and probability metrics with integer row weights (research R5). Pure NumPy.

A weight is the number of times a row appears in a bootstrap resample; every metric equals the
same metric on physically repeated rows. Rank metrics use the raw score, Brier score and
calibration use the calibrated probability.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


class Scored:
    """One set of scored rows, sorted once and reused for every resample."""

    def __init__(
        self,
        label: np.ndarray,
        score: np.ndarray,
        probability: np.ndarray,
        cutoff: np.ndarray,
        key: np.ndarray,
    ) -> None:
        self.label = np.asarray(label, dtype=float)
        self.probability = np.asarray(probability, dtype=float)
        score = np.asarray(score, dtype=float)
        cutoff = np.asarray(cutoff)
        # best score first; ties ordered by `key` (only top-k depends on it)
        self.order = np.lexsort((np.asarray(key), -score))
        ranked = score[self.order]
        self.tie_ends = np.flatnonzero(np.r_[ranked[1:] != ranked[:-1], True])
        ordered_cutoffs = cutoff[self.order]
        self.by_cutoff = [self.order[ordered_cutoffs == c] for c in np.unique(cutoff)]
        self.values, self.value_of = np.unique(self.probability, return_inverse=True)

    def metrics(
        self, top_k: Sequence[float], bins: int, weights: np.ndarray | None = None
    ) -> dict[str, float] | None:
        """Every metric by name, or None when the weighted rows hold only one class."""
        w = np.ones(len(self.label)) if weights is None else np.asarray(weights, dtype=float)
        total = w.sum()
        positives = float(w @ self.label)
        if positives <= 0 or positives >= total:
            return None

        ranked_w = w[self.order]
        tp = np.cumsum(ranked_w * self.label[self.order])[self.tie_ends]
        seen = np.cumsum(ranked_w)[self.tie_ends]
        fp = seen - tp
        precision = np.divide(tp, seen, out=np.zeros_like(tp), where=seen > 0)
        heights = tp + np.r_[0.0, tp[:-1]]
        out = {
            "pr_auc": float(np.diff(tp, prepend=0.0) @ precision / positives),
            "roc_auc": float(
                np.diff(fp, prepend=0.0) @ heights / (2 * positives * (total - positives))
            ),
            "brier": float(w @ (self.probability - self.label) ** 2 / total),
        }
        table = self.calibration(bins, w)
        out["ece"] = float(sum(b["rows"] * abs(b["predicted"] - b["observed"]) for b in table))
        out["ece"] /= float(total)
        for share in top_k:
            out.update(self._top(share, w))
        return out

    def calibration(self, bins: int, weights: np.ndarray | None = None) -> list[dict[str, float]]:
        """Equal-count bins by probability; rows with equal probability are split evenly."""
        w = np.ones(len(self.label)) if weights is None else np.asarray(weights, dtype=float)
        size = len(self.values)
        count = np.bincount(self.value_of, weights=w, minlength=size)
        churned = np.bincount(self.value_of, weights=w * self.label, minlength=size)
        position = np.r_[0.0, np.cumsum(count)]
        total = position[-1]
        edges = np.ceil(np.arange(bins + 1) * total / bins - 1e-9)
        rows = np.diff(edges)
        predicted = np.diff(np.interp(edges, position, np.r_[0.0, np.cumsum(count * self.values)]))
        observed = np.diff(np.interp(edges, position, np.r_[0.0, np.cumsum(churned)]))
        return [
            {"rows": float(n), "predicted": float(p / n), "observed": float(o / n)}
            for n, p, o in zip(rows, predicted, observed, strict=True)
            if n > 0
        ]

    def _top(self, share: float, w: np.ndarray) -> dict[str, float]:
        recall, precision, lift = [], [], []
        for index in self.by_cutoff:
            here = w[index]
            total = here.sum()
            positives = float(here @ self.label[index])
            if positives <= 0:
                continue
            take_n = math.ceil(share * total - 1e-9)
            taken = np.minimum(here, np.maximum(take_n - (np.cumsum(here) - here), 0.0))
            hits = float(taken @ self.label[index])
            recall.append(hits / positives)
            precision.append(hits / take_n)
            lift.append(hits / take_n / (positives / total))
        name = f"at_{round(share * 100)}"
        return {
            f"recall_{name}": float(np.mean(recall)),
            f"precision_{name}": float(np.mean(precision)),
            f"lift_{name}": float(np.mean(lift)),
        }
