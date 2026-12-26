"""Weighted metrics against paper-worked values (feature 004, FR-007, SC-005)."""

import numpy as np
import pytest

from churn.metrics import Scored

# Six rows, one cutoff, sorted by score. Positives at ranks 1, 3 and 6.
Y = np.array([1, 0, 1, 0, 0, 1])
P = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4])


def scored(y=Y, score=P, prob=P, cutoff=None, key=None):
    n = len(y)
    return Scored(
        y,
        score,
        prob,
        np.zeros(n, dtype=int) if cutoff is None else cutoff,
        np.arange(n) if key is None else key,
    )


def test_paper_values():
    got = scored().metrics(top_k=(0.1, 0.2), bins=2)
    # AP = (1/1 + 2/3 + 3/6) / 3
    assert got["pr_auc"] == pytest.approx((1 + 2 / 3 + 0.5) / 3)
    # positive-above-negative pairs: 3 + 2 + 0 of 9
    assert got["roc_auc"] == pytest.approx(5 / 9)
    # (.01 + .64 + .09 + .36 + .25 + .36) / 6
    assert got["brier"] == pytest.approx(1.71 / 6)
    # bins of 3 by probability: (.5 vs 1/3) and (.8 vs 2/3), averaged
    assert got["ece"] == pytest.approx(0.15)
    # top 10% = ceil(0.6) = 1 row; top 20% = ceil(1.2) = 2 rows; base rate 0.5
    assert got["precision_at_10"] == pytest.approx(1.0)
    assert got["recall_at_10"] == pytest.approx(1 / 3)
    assert got["lift_at_10"] == pytest.approx(2.0)
    assert got["precision_at_20"] == pytest.approx(0.5)
    assert got["recall_at_20"] == pytest.approx(1 / 3)
    assert got["lift_at_20"] == pytest.approx(1.0)


def test_weights_equal_repeated_rows():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 40)
    score = rng.integers(0, 8, 40) / 8  # many ties
    cutoff = rng.integers(0, 2, 40)
    key = rng.permutation(40)
    w = rng.integers(0, 4, 40)
    rows = np.repeat(np.arange(40), w)
    a = scored(y, score, score, cutoff, key).metrics((0.1, 0.2), 5, weights=w)
    b = scored(y[rows], score[rows], score[rows], cutoff[rows], key[rows]).metrics((0.1, 0.2), 5)
    assert a.keys() == b.keys()
    for name in a:
        assert a[name] == pytest.approx(b[name]), name


def test_rank_metrics_use_score_and_brier_uses_probability():
    got = scored(prob=np.full(6, 0.5)).metrics((0.1,), 2)
    assert got["pr_auc"] == pytest.approx((1 + 2 / 3 + 0.5) / 3)
    assert got["brier"] == pytest.approx(0.25)
    assert got["ece"] == pytest.approx(0.0)


def test_ties_broken_by_key():
    y = np.array([0, 1])
    s = np.array([0.5, 0.5])
    assert scored(y, s, s, key=np.array([1, 0])).metrics((0.5,), 1)["precision_at_50"] == 1.0
    assert scored(y, s, s, key=np.array([0, 1])).metrics((0.5,), 1)["precision_at_50"] == 0.0


def test_top_k_averaged_over_cutoffs():
    y = np.array([1, 0, 0, 1])
    s = np.array([0.9, 0.1, 0.9, 0.1])
    got = scored(y, s, s, cutoff=np.array([0, 0, 1, 1])).metrics((0.5,), 1)
    assert got["precision_at_50"] == pytest.approx(0.5)


def test_one_class_returns_none():
    assert scored(np.zeros(6, dtype=int)).metrics((0.1,), 2) is None
    assert scored().metrics((0.1,), 2, weights=np.array([1, 0, 1, 0, 0, 1])) is None
