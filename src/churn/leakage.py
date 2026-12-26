"""Leakage checks and the per-build table checks.

Each check returns a CheckResult. The mutation checks rebuild features or labels from a mutated
in-memory copy of the events and compare; the original store is never changed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from sklearn.metrics import average_precision_score, roc_auc_score

from .config import EVENTS_TABLE, Settings
from .labels import label_rows

NULLABLE_PREFIXES = ("mean_duration_", "win_rate_")
SHIFT_DAYS = 30


# Offsets from chance smaller than this are numerical noise, not leakage (constitution 3.0.0).
CHANCE_TOLERANCE = 0.005


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


def is_nullable(column: str) -> bool:
    """True for the only features that may be NULL before imputation."""
    return column.startswith(NULLABLE_PREFIXES)


# ---- per-build checks --------------------------------------------------------------------------


def check_unique_key(table: pd.DataFrame) -> CheckResult:
    """(player_hash, cutoff) must be unique."""
    n = int(table.duplicated(["player_hash", "cutoff"]).sum())
    detail = f"{n} duplicate (player, cutoff) keys" if n else ""
    return CheckResult("unique_key", n == 0, detail)


def check_finite(table: pd.DataFrame, columns: tuple[str, ...]) -> CheckResult:
    """No NaN or infinity, except NULL in the nullable features."""
    for name in columns:
        values = table[name].to_numpy(dtype=float, na_value=np.nan)
        bad = np.isinf(values) if is_nullable(name) else ~np.isfinite(values)
        if bad.any():
            detail = f"feature '{name}' has {int(bad.sum())} non-finite values"
            return CheckResult("non_finite", False, detail)
    return CheckResult("non_finite", True, "")


def check_suspicious_features(
    val: pd.DataFrame, columns: tuple[str, ...], settings: Settings
) -> CheckResult:
    """Fail when one feature alone separates the labels too well and nobody has reviewed it."""
    name = "suspicious_feature"
    if val["label"].nunique() < 2:
        return CheckResult(name, False, "suspicious-feature check needs both classes in validation")
    reviewed = {entry.feature for entry in settings.leakage.reviewed_features}
    flagged: list[str] = []
    accepted: list[str] = []
    for column in columns:
        values = val[column].to_numpy(dtype=float, na_value=np.nan)
        present = ~np.isnan(values)
        labels = val["label"].to_numpy()[present]
        if np.unique(labels).size < 2:
            continue
        auc = float(roc_auc_score(labels, values[present]))
        auc = max(auc, 1.0 - auc)
        if auc <= settings.leakage.suspicious_auc:
            continue
        if column in reviewed:
            accepted.append(f"reviewed feature '{column}' (AUC {auc:.3f})")
        else:
            flagged.append(
                f"suspicious feature '{column}' (AUC {auc:.3f}) is not in leakage.reviewed_features"
            )
    return CheckResult(name, not flagged, "; ".join(flagged or accepted))


# ---- mutation checks ---------------------------------------------------------------------------


def mutate_events(
    con: duckdb.DuckDBPyConnection, cutoff: date, mode: str
) -> duckdb.DuckDBPyConnection:
    """A new in-memory store holding a mutated copy of the events.

    Future modes change events at or after the cutoff: `delete`, `duplicate`, `shift_later`.
    Past modes change events before it: `drop_one_active` removes each player's latest earlier
    event, `duplicate_earlier` copies every earlier event one hour back.
    """
    c = f"TIMESTAMP '{datetime.combine(cutoff, time.min):%Y-%m-%d %H:%M:%S}'"
    queries = {
        "delete": f"SELECT * FROM source WHERE event_time < {c}",
        "duplicate": (
            f"SELECT * FROM source UNION ALL SELECT * FROM source WHERE event_time >= {c}"
        ),
        "shift_later": (
            "SELECT * REPLACE (CASE WHEN event_time >= "
            f"{c} THEN event_time + INTERVAL {SHIFT_DAYS} DAY ELSE event_time END AS event_time) "
            "FROM source"
        ),
        "drop_one_active": (
            "WITH ranked AS (SELECT *, row_number() OVER ("
            f"PARTITION BY player_hash, event_time < {c} ORDER BY event_time DESC) AS rank "
            "FROM source) SELECT * EXCLUDE (rank) FROM ranked "
            f"WHERE NOT (event_time < {c} AND rank = 1)"
        ),
        "duplicate_earlier": (
            "SELECT * FROM source UNION ALL "
            "SELECT * REPLACE (event_time - INTERVAL 1 HOUR AS event_time) FROM source "
            f"WHERE event_time < {c}"
        ),
    }
    if mode not in queries:
        raise ValueError(f"unknown mutation mode '{mode}'")
    source = con.execute(f"SELECT * FROM {EVENTS_TABLE}").df()
    mutated = duckdb.connect(":memory:")
    mutated.register("source", source)
    mutated.execute(f"CREATE TABLE {EVENTS_TABLE} AS {queries[mode]}")
    mutated.unregister("source")
    return mutated


def _difference(before: pd.DataFrame, after: pd.DataFrame) -> str:
    """Empty string when the frames are exactly equal, otherwise what differs."""
    if len(before) != len(after):
        return f"row count changed from {len(before)} to {len(after)}"
    if list(before.columns) != list(after.columns):
        return "columns changed"
    before = before.sort_values("player_hash").reset_index(drop=True)
    after = after.sort_values("player_hash").reset_index(drop=True)
    changed = [c for c in before.columns if not before[c].equals(after[c])]
    return f"values changed in: {', '.join(changed)}" if changed else ""


def _default_feature_fn() -> Callable:
    from .features import compute_features  # imported here: features imports this module

    return compute_features


def _compare_features(
    con, settings, columns, cutoff, mode: str, feature_fn: Callable | None
) -> str:
    build = feature_fn or _default_feature_fn()
    before = build(con, cutoff, settings, columns)
    mutated = mutate_events(con, cutoff, mode)
    try:
        after = build(mutated, cutoff, settings, columns)
    finally:
        mutated.close()
    return _difference(before, after)


def check_future_mutation(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    columns: tuple[str, ...],
    cutoff: date,
    mode: str,
    feature_fn: Callable | None = None,
) -> CheckResult:
    """Changing events at or after the cutoff must leave every feature identical."""
    difference = _compare_features(con, settings, columns, cutoff, mode, feature_fn)
    return CheckResult("future_mutation", not difference, difference)


def check_sensitivity(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    columns: tuple[str, ...],
    cutoff: date,
    feature_fn: Callable | None = None,
) -> CheckResult:
    """Changing events before the cutoff must change something, or the mutation check is blind."""
    difference = _compare_features(con, settings, columns, cutoff, "drop_one_active", feature_fn)
    detail = difference or "no feature changed after removing earlier events: check cannot fail"
    return CheckResult("sensitivity", bool(difference), detail)


def check_label_isolation(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    cutoff: date,
    label_fn: Callable | None = None,
) -> CheckResult:
    """Changing history without touching the outcome window must leave every label identical."""
    build = label_fn or label_rows
    before = build(con, cutoff, settings)
    mutated = mutate_events(con, cutoff, "duplicate_earlier")
    try:
        after = build(mutated, cutoff, settings)
    finally:
        mutated.close()
    difference = _difference(before, after)
    return CheckResult("label_isolation", not difference, difference)


# ---- shuffled labels ---------------------------------------------------------------------------


def check_shuffled_labels(
    train: pd.DataFrame,
    val: pd.DataFrame,
    fit_score: Callable,
    seed: int,
    shuffles: int,
) -> CheckResult:
    """Models trained on random labels must rank validation rows no better than chance on average.

    `fit_score(train_rows, train_labels, val_rows)` returns one score per validation row and must
    learn from `train_labels` (`train_rows` is passed without its label column). The random labels
    are half ones and half zeros, and each labelling is followed by its flip, all drawn from `seed`
    (`shuffles` fits, rounded up to a whole pair). Flipping reverses the ranking of a clean model,
    so a pair averages 0.5 whatever the real churn rate is, while knowledge of the validation
    answers lifts both halves. Passes when the 95% t-interval of the pair means comes within
    `CHANCE_TOLERANCE` of 0.5. The mean PR-AUC is reported only.
    """
    if shuffles < 4:
        raise ValueError("shuffled-label check needs at least 4 shuffles")
    name = "shuffled_labels"
    labels = val["label"].to_numpy()
    if np.unique(labels).size < 2:
        return CheckResult(name, False, "shuffled-label check needs both classes in validation")
    rng = np.random.default_rng(seed)
    train_rows = train.drop(columns="label")
    balanced = np.arange(len(train)) % 2
    pairs = (shuffles + 1) // 2
    auc = np.empty((pairs, 2))
    precision = np.empty((pairs, 2))
    for i in range(pairs):
        drawn = rng.permutation(balanced)
        for j, random_labels in enumerate((drawn, 1 - drawn)):
            scores = np.asarray(fit_score(train_rows, random_labels, val), dtype=float)
            auc[i, j] = roc_auc_score(labels, scores)
            precision[i, j] = average_precision_score(labels, scores)
    means = auc.mean(axis=1)
    mean = float(means.mean())
    half = float(student_t.ppf(0.975, pairs - 1) * means.std(ddof=1) / np.sqrt(pairs))
    low, high = mean - half, mean + half
    detail = (
        f"mean shuffled-label ROC-AUC {mean:.4f} over {2 * pairs} shuffles, 95% interval "
        f"[{low:.4f}, {high:.4f}] must come within {CHANCE_TOLERANCE} of "
        f"0.5; mean PR-AUC {precision.mean():.4f} "
        f"(base rate {labels.mean():.4f})"
    )
    passed = low - CHANCE_TOLERANCE <= 0.5 <= high + CHANCE_TOLERANCE
    return CheckResult(name, bool(passed), detail)
