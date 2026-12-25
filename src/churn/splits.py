"""Time-ordered splits and held-out players (constitution Principle IV, TRD splits section).

Whole cutoffs go to train, validation or test in time order, with at least `split.gap_days`
between splits; cutoffs inside a gap are dropped. A fixed share of players, chosen by a keyed hash
with the first config seed, never appears in train or validation: their test-period rows form the
separate `heldout_test` group. Models read rows only through `load_partitions`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from .config import Settings
from .errors import InputError
from .features import FEATURES_TABLE, Imputer, feature_columns
from .leakage import CheckResult
from .log import log_rows

SPLIT_NAMES = ("train", "validation", "test", "heldout_test")
SPLITS_TABLE = "splits"
KEY = ["player_hash", "cutoff"]
# test and heldout_test cover the same cutoffs, so they are one period for the gap check.
PERIODS = (("train",), ("validation",), ("test", "heldout_test"))


# ---- cutoff assignment --------------------------------------------------------------------------


def _needed(settings: Settings) -> int:
    """Fewest cutoffs that can fill every split at the configured cadence."""
    s = settings.split
    per_gap = math.ceil(s.gap_days / settings.cutoffs.cadence_days) - 1
    return s.test_cutoffs + s.val_cutoffs + 1 + 2 * per_gap


def assign_cutoffs(cutoffs: Iterable[date], settings: Settings) -> dict[date, str]:
    """Split name for each kept cutoff; cutoffs that fall inside a gap are absent.

    Test takes the latest `test_cutoffs`; validation the latest `val_cutoffs` at least `gap_days`
    before the first test cutoff; train every cutoff at least `gap_days` before the first
    validation cutoff.
    """
    s = settings.split
    ordered = sorted(set(cutoffs))
    test = ordered[-s.test_cutoffs :] if len(ordered) >= s.test_cutoffs else []
    validation: list[date] = []
    train: list[date] = []
    if test:
        before_test = [c for c in ordered if (test[0] - c).days >= s.gap_days]
        if len(before_test) >= s.val_cutoffs:
            validation = before_test[-s.val_cutoffs :]
            train = [c for c in ordered if (validation[0] - c).days >= s.gap_days]
    if not train:
        raise InputError(
            f"not enough cutoffs for splits: {len(ordered)} available, {_needed(settings)} needed"
        )
    names = [("train", train), ("validation", validation), ("test", test)]
    return {c: name for name, group in names for c in group}


# ---- held-out players ---------------------------------------------------------------------------


def is_heldout(player_hash: str, seed: int, share: float) -> bool:
    """True when the keyed hash of the player, read as a number in [0, 1), is below `share`."""
    key = f"split-heldout:{seed}".encode()
    digest = hmac.new(key, player_hash.encode(), hashlib.sha256).digest()
    return int.from_bytes(digest[:8], "big") / 2**64 < share


# ---- checks -------------------------------------------------------------------------------------


def check_one_split_per_row(rows: pd.DataFrame) -> CheckResult:
    """No (player, cutoff) appears twice."""
    dupes = int(rows.duplicated(KEY).sum())
    detail = "" if not dupes else f"{dupes} (player, cutoff) rows appear in more than one split"
    return CheckResult("one_split_per_row", dupes == 0, detail)


def check_gap(rows: pd.DataFrame, gap_days: int) -> CheckResult:
    """Each period starts at least `gap_days` after the previous period's last cutoff."""
    spans = []
    for period in PERIODS:
        cutoffs = rows.loc[rows["split"].isin(period), "cutoff"]
        if len(cutoffs):
            spans.append(("/".join(period), min(cutoffs), max(cutoffs)))
    for (prev, _, prev_end), (name, start, _) in zip(spans, spans[1:], strict=False):
        days = (start - prev_end).days
        if days < gap_days:
            detail = f"{name} starts {days} days after {prev} ends; needs at least {gap_days}"
            return CheckResult("gap", False, detail)
    return CheckResult("gap", True, "")


def check_heldout_isolated(rows: pd.DataFrame, heldout: set[str]) -> CheckResult:
    """No held-out player has a train or validation row."""
    early = rows.loc[rows["split"].isin(["train", "validation"]), "player_hash"]
    leaked = len(set(early) & heldout)
    detail = "" if not leaked else f"{leaked} held-out players appear in train or validation"
    return CheckResult("heldout_isolated", leaked == 0, detail)


def check_both_classes(rows: pd.DataFrame) -> CheckResult:
    """Every split has rows with label 0 and label 1."""
    one_class = [
        name for name in SPLIT_NAMES if rows.loc[rows["split"] == name, "label"].nunique() < 2
    ]
    detail = "" if not one_class else f"splits without both labels: {', '.join(one_class)}"
    return CheckResult("both_classes", not one_class, detail)


# ---- building the assignment --------------------------------------------------------------------


def _as_dates(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values).dt.date


def build_splits(
    features: pd.DataFrame,
    settings: Settings,
    quality: dict[str, Any],
    feature_report: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Assign feature rows to splits, run every check and build the split report.

    Cutoffs come from the feature report, so a cutoff with no rows still counts for the gaps.
    Raises InputError on the first failed check; nothing is written here.
    """
    s = settings.split
    seed = settings.seeds[0]
    rows = features[[*KEY, "label"]].copy()
    rows["cutoff"] = _as_dates(rows["cutoff"])
    all_cutoffs = [date.fromisoformat(c["cutoff"]) for c in feature_report["cutoffs"]]
    by_cutoff = assign_cutoffs(all_cutoffs, settings)

    players = sorted(rows["player_hash"].unique())
    heldout = {p for p in players if is_heldout(p, seed, s.heldout_player_share)}
    rows["split"] = rows["cutoff"].map(by_cutoff)
    in_gap = rows["split"].isna()
    is_held = rows["player_hash"].isin(heldout)
    early = rows["split"].isin(["train", "validation"])
    rows.loc[is_held & (rows["split"] == "test"), "split"] = "heldout_test"
    kept = rows[~in_gap & ~(is_held & early)].sort_values(["cutoff", "player_hash"])
    kept = kept.reset_index(drop=True)
    log_rows("split.assign", len(rows), len(kept))

    checks = [
        check_one_split_per_row(kept),
        check_gap(kept, s.gap_days),
        check_heldout_isolated(kept, heldout),
        check_both_classes(kept),
    ]
    for result in checks:
        if not result.passed:
            raise InputError(f"split check '{result.name}' failed: {result.detail}")

    report = {
        "checks": {r.name: {"detail": r.detail, "status": "passed"} for r in checks},
        "config": {**asdict(s), "seed": seed},
        "data_origin": quality["data_origin"],
        "dropped_cutoffs": [
            {"cutoff": c.isoformat(), "rows": int((rows["cutoff"] == c).sum())}
            for c in sorted(all_cutoffs)
            if c not in by_cutoff
        ],
        "heldout": {
            "players": len(heldout),
            "rows_dropped": int((is_held & early).sum()),
            "share_actual": round(len(heldout) / len(players), 6) if players else 0.0,
        },
        "rows_in": len(rows),
        "rows_out": len(kept),
        "splits": {name: _summary(kept, name, by_cutoff) for name in SPLIT_NAMES},
    }
    return kept[[*KEY, "split"]], report


def _summary(rows: pd.DataFrame, name: str, by_cutoff: dict[date, str]) -> dict[str, Any]:
    part = rows[rows["split"] == name]
    base = "test" if name == "heldout_test" else name
    return {
        "churn_rate": round(float(part["label"].mean()), 6) if len(part) else None,
        "cutoffs": [c.isoformat() for c in sorted(c for c, n in by_cutoff.items() if n == base)],
        "players": int(part["player_hash"].nunique()),
        "rows": len(part),
    }


# ---- reading and writing ------------------------------------------------------------------------

STALE = "features were built with different windows: run 'churn build' again"


def read_feature_report(settings: Settings, quality: dict[str, Any]) -> dict[str, Any]:
    """The feature report, checked against the current windows, horizon and feature columns."""
    path = Path(settings.paths.reports_dir) / "feature_report.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError("features table is missing or empty: run 'churn build' first") from None
    expected = {
        "activity_days": settings.windows.activity_days,
        "horizon_days": settings.windows.horizon_days,
        "feature_columns": list(feature_columns(settings, quality)),
    }
    if any(report.get(k) != v for k, v in expected.items()):
        raise InputError(STALE)
    return report


def read_features(con: duckdb.DuckDBPyConnection, feature_report: dict[str, Any]) -> pd.DataFrame:
    """The features table; stops when it is missing, empty or differs from its report."""
    try:
        table = con.execute(f"SELECT * FROM {FEATURES_TABLE}").df()
    except duckdb.CatalogException:
        table = pd.DataFrame()
    if table.empty:
        raise InputError("features table is missing or empty: run 'churn build' first")
    expected = [*KEY, "label", *feature_report["feature_columns"]]
    if list(table.columns) != expected or len(table) != feature_report["rows_total"]:
        raise InputError(STALE)
    return table


def write_splits_table(con: duckdb.DuckDBPyConnection, assignment: pd.DataFrame) -> None:
    """Replace table `splits` (player_hash, cutoff DATE, split)."""
    con.register("assignment_df", assignment)
    try:
        con.execute(f"DROP TABLE IF EXISTS {SPLITS_TABLE}")
        con.execute(
            f"CREATE TABLE {SPLITS_TABLE} AS SELECT player_hash, CAST(cutoff AS DATE) AS cutoff, "
            "split FROM assignment_df ORDER BY cutoff, player_hash"
        )
    finally:
        con.unregister("assignment_df")


def write_split_report(report: dict[str, Any], settings: Settings) -> Path:
    """Write reports/split_report.json: sorted keys, two-space indent, trailing newline."""
    out_dir = Path(settings.paths.reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "split_report.json"
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


# ---- model inputs -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Partitions:
    """Rows for every model, imputed with medians fitted on `train` only."""

    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    heldout_test: pd.DataFrame
    columns: tuple[str, ...]
    imputer: Imputer


def load_partitions(con: duckdb.DuckDBPyConnection, settings: Settings) -> Partitions:
    """Features joined to splits: the only way models read rows. Do not re-split or re-impute."""
    try:
        joined = con.execute(
            f"SELECT f.*, s.split FROM {FEATURES_TABLE} f JOIN {SPLITS_TABLE} s "
            "USING (player_hash, cutoff) ORDER BY f.cutoff, f.player_hash"
        ).df()
    except duckdb.CatalogException:
        raise InputError("splits table is missing: run 'churn split' first") from None
    joined["cutoff"] = _as_dates(joined["cutoff"])
    columns = tuple(c for c in joined.columns if c not in (*KEY, "label", "split"))
    frames = {
        name: joined.loc[joined["split"] == name, [*KEY, "label", *columns]].reset_index(drop=True)
        for name in SPLIT_NAMES
    }
    imputer = Imputer().fit(frames["train"])
    imputed = {name: imputer.apply(frame) for name, frame in frames.items()}
    return Partitions(**imputed, columns=columns, imputer=imputer)
