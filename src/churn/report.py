"""Figures and the ranked risk list, built from saved predictions (aggregates only in figures)."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import precision_recall_curve  # noqa: E402

from .config import Settings  # noqa: E402
from .errors import InputError  # noqa: E402

BINS = 10


def _save(figure: plt.Figure, path: Path, title: str, origin: str) -> None:
    mark = " (simulated)" if origin == "simulated" else ""
    figure.axes[0].set_title(f"{title}, test period{mark}")
    figure.axes[0].legend()
    figure.savefig(path, dpi=120, bbox_inches="tight", metadata={"Software": None})
    plt.close(figure)


def _lift(frame: pd.DataFrame) -> np.ndarray:
    """Churn rate in each tenth of the ranking, over the overall rate, averaged over cutoffs."""
    lifts = []
    for _, rows in frame.groupby("cutoff"):
        label = rows.sort_values("score", ascending=False, kind="stable")["label"].to_numpy()
        if label.sum() == 0:
            continue
        lifts.append([part.mean() / label.mean() for part in np.array_split(label, BINS)])
    return np.mean(lifts, axis=0)


def write_figures(
    predictions: dict[tuple[str, int], pd.DataFrame], summary: dict[str, Any], settings: Settings
) -> None:
    """PR curve, calibration and lift by decile for the test group, first seed."""
    out = Path(settings.paths.reports_dir) / "figures"
    out.mkdir(parents=True, exist_ok=True)
    origin = summary["data_origin"]
    test = {
        name: frame[frame["split"] == "test"]
        for (name, seed), frame in predictions.items()
        if seed == settings.seeds[0]
    }

    figure, axes = plt.subplots(figsize=(6, 4.5))
    for name, frame in test.items():
        precision, recall, _ = precision_recall_curve(frame["label"], frame["score"])
        axes.step(recall, precision, where="post", label=name)
    axes.set(xlabel="recall", ylabel="precision", ylim=(0, 1.02))
    _save(figure, out / "pr_curve.png", "Precision and recall", origin)

    figure, axes = plt.subplots(figsize=(6, 4.5))
    axes.plot([0, 1], [0, 1], "k--", linewidth=1, label="perfect")
    for name, table in summary["groups"]["test"]["calibration"].items():
        if name != "constant":
            points = [(b["predicted"], b["observed"]) for b in table]
            axes.plot(*zip(*points, strict=True), marker="o", label=name)
    axes.set(xlabel="predicted churn", ylabel="observed churn")
    _save(figure, out / "calibration.png", "Calibration", origin)

    figure, axes = plt.subplots(figsize=(6, 4.5))
    for name, frame in test.items():
        if name != "constant":
            axes.plot(range(1, BINS + 1), _lift(frame), marker="o", label=name)
    axes.axhline(1, color="k", linestyle="--", linewidth=1)
    axes.set(xlabel="risk decile (1 = highest)", ylabel="lift over base rate")
    _save(figure, out / "lift.png", "Lift by decile", origin)


def best_model(settings: Settings) -> str:
    """The trained model with the best mean validation PR-AUC."""
    path = Path(settings.paths.reports_dir) / "train_report.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError("train report is missing: run 'churn train' first") from None
    scores = {
        name: float(np.mean([r["validation_pr_auc"] for r in seeds.values()]))
        for name, seeds in report["models"].items()
        if name != "constant"
    }
    return max(scores, key=scores.get)


def ranked_list(
    frame: pd.DataFrame, cutoff: str, top_k: Sequence[float], seed: int
) -> tuple[pd.DataFrame, dict[float, float]]:
    """Rows of one cutoff by raw score (seeded tie order) and the churn rate at each top share."""
    days = pd.to_datetime(frame["cutoff"]).dt.strftime("%Y-%m-%d")
    rows = frame[days == cutoff].sort_values("player_hash")
    if rows.empty:
        raise InputError(f"no predictions for cutoff {cutoff}")
    key = np.random.default_rng([seed, 1]).permutation(len(rows))
    rows = rows.iloc[np.lexsort((key, -rows["score"].to_numpy()))]
    rates = {
        share: float(rows["label"].iloc[: math.ceil(share * len(rows) - 1e-9)].mean())
        for share in top_k
    }
    return rows.reset_index(drop=True), rates
