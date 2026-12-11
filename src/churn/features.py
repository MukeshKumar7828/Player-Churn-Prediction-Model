"""Features computed only from events strictly before the cutoff.

Every feature query selects from `history_before(cutoff)` and from nothing else, so the leakage
tests have one place to target. `feature_columns` is the single definition of names and order.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from .config import EVENTS_TABLE, Settings
from .errors import InputError
from .labels import all_label_rows
from .leakage import (
    CheckResult,
    check_finite,
    check_suspicious_features,
    check_unique_key,
    is_nullable,
)
from .log import log_rows
from .windows import activity_window, store_cutoffs

FEATURES_TABLE = "features"
_OPTIONAL = {"duration_s": "duration", "outcome": "outcome"}


def _optional_columns(settings: Settings) -> dict[str, tuple[str, str]]:
    a = settings.windows.activity_days
    return {
        "duration_s": (f"mean_duration_{a}d", "duration_missing"),
        "outcome": (f"win_rate_{a}d", "outcome_missing"),
    }


def _all_columns(settings: Settings) -> list[str]:
    a = settings.windows.activity_days
    windows = sorted(set(settings.windows.feature_days))
    short = windows[0]
    return [
        "days_since_last_event",
        "days_since_first_event_in_window",
        *[f"events_{w}d" for w in windows],
        f"active_days_{a}d",
        f"trend_{short}_vs_prev_{a - short}",
        f"gap_max_{a}d",
        f"mean_duration_{a}d",
        f"weekend_share_{a}d",
        f"win_rate_{a}d",
        "tenure_days",
        "low_history",
        "duration_missing",
        "outcome_missing",
        "tenure_censored",
    ]


def _dropped(settings: Settings, quality: dict[str, Any]) -> dict[str, str]:
    """Optional features that do not exist for this data, with the reason."""
    dropped: dict[str, str] = {}
    for field, names in _optional_columns(settings).items():
        if not quality["optional_fields"][field]["kept"]:
            reason = (
                f"optional field '{field}' was not kept at ingest ({_OPTIONAL[field]} coverage)"
            )
            dropped.update(dict.fromkeys(names, reason))
    return dropped


def feature_columns(settings: Settings, quality: dict[str, Any]) -> tuple[str, ...]:
    """The ordered feature list: the single source of truth for names and order."""
    dropped = _dropped(settings, quality)
    return tuple(name for name in _all_columns(settings) if name not in dropped)


def history_before(cutoff: date) -> str:
    """The only relation features may read: events strictly before the cutoff."""
    return (
        f"(SELECT * FROM {EVENTS_TABLE} WHERE event_time < TIMESTAMP '{cutoff:%Y-%m-%d} 00:00:00')"
    )


def _feature_sql(cutoff: date, settings: Settings) -> str:
    a = settings.windows.activity_days
    windows = sorted(set(settings.windows.feature_days))
    short = windows[0]
    start, t = activity_window(cutoff, a)

    def stamp(value) -> str:
        return f"TIMESTAMP '{value:%Y-%m-%d %H:%M:%S}'"

    def days_before_cutoff(expr: str) -> str:
        return f"(epoch_us({stamp(t)}) - epoch_us({expr})) / 86400000000.0"

    counts = ",\n".join(
        f"count(*) FILTER (WHERE event_time >= {stamp(activity_window(cutoff, w)[0])}) "
        f"AS events_{w}d"
        for w in windows
    )
    return f"""
        WITH history AS (SELECT * FROM {history_before(cutoff)}),
        recent AS (SELECT * FROM history WHERE event_time >= {stamp(start)}),
        gaps AS (
            SELECT player_hash,
                   (epoch_us(event_time) - epoch_us(lag(event_time) OVER (
                       PARTITION BY player_hash ORDER BY event_time
                   ))) / 86400000000.0 AS gap
            FROM recent
        ),
        gap_max AS (
            SELECT player_hash, coalesce(max(gap), 0.0) AS gap_max FROM gaps GROUP BY player_hash
        ),
        shape AS (
            SELECT player_hash,
                   {days_before_cutoff("max(event_time)")} AS days_since_last,
                   {days_before_cutoff("min(event_time)")} AS days_since_first,
                   count(*) AS n_recent,
                   count(DISTINCT CAST(event_time AS DATE)) AS active_days,
                   avg(duration_s) AS mean_duration,
                   count(*) FILTER (WHERE isodow(event_time) >= 6) / count(*) AS weekend_share,
                   count(*) FILTER (WHERE outcome = 'win')
                       / nullif(count(*) FILTER (WHERE outcome IN ('win', 'loss')), 0)
                       AS win_rate
            FROM recent GROUP BY player_hash
        ),
        ever AS (
            SELECT player_hash, min(event_time) AS first_event, {counts}
            FROM history GROUP BY player_hash
        ),
        data_start AS (SELECT CAST(min(event_time) AS DATE) AS day FROM history)
        SELECT s.player_hash,
               s.days_since_last AS days_since_last_event,
               s.days_since_first AS days_since_first_event_in_window,
               {", ".join(f"e.events_{w}d" for w in windows)},
               s.active_days AS active_days_{a}d,
               e.events_{short}d / {short}.0
                   - (e.events_{a}d - e.events_{short}d) / {a - short}.0
                   AS trend_{short}_vs_prev_{a - short},
               g.gap_max AS gap_max_{a}d,
               s.mean_duration AS mean_duration_{a}d,
               s.weekend_share AS weekend_share_{a}d,
               s.win_rate AS win_rate_{a}d,
               {days_before_cutoff("e.first_event")} AS tenure_days,
               CAST(s.n_recent = 1 AS BIGINT) AS low_history,
               CAST(s.mean_duration IS NULL AS BIGINT) AS duration_missing,
               CAST(s.win_rate IS NULL AS BIGINT) AS outcome_missing,
               CAST(CAST(e.first_event AS DATE) = d.day AS BIGINT) AS tenure_censored
        FROM shape s
        JOIN ever e USING (player_hash)
        JOIN gap_max g USING (player_hash)
        CROSS JOIN data_start d
        ORDER BY s.player_hash
    """


def compute_features(
    con: duckdb.DuckDBPyConnection,
    cutoff: date,
    settings: Settings,
    columns: tuple[str, ...],
) -> pd.DataFrame:
    """`player_hash` plus `columns` for every player active at `cutoff`, unimputed."""
    out = con.execute(_feature_sql(cutoff, settings)).df()
    out = out[["player_hash", *columns]].copy()
    for name in columns:
        kind = "int64" if name.startswith(("events_", "active_days_")) else None
        if name in ("low_history", "duration_missing", "outcome_missing", "tenure_censored"):
            kind = "int64"
        out[name] = out[name].astype(kind or "float64")
    return out


class Imputer:
    """Median imputation of the nullable features, fitted on training rows only."""

    def __init__(self) -> None:
        self.medians: dict[str, float] | None = None

    def fit(self, train_rows: pd.DataFrame) -> Imputer:
        """Store the median of each nullable column over its non-NULL training values."""
        self.medians = {
            name: float(train_rows[name].median())
            for name in train_rows.columns
            if is_nullable(name)
        }
        return self

    def apply(self, rows: pd.DataFrame) -> pd.DataFrame:
        """A copy of `rows` with NULLs in the nullable columns filled by the training medians."""
        if self.medians is None:
            raise InputError("imputer: call fit before apply")
        out = rows.copy()
        for name in out.columns:
            if not is_nullable(name):
                continue
            median = self.medians.get(name, np.nan)
            if np.isnan(median):
                raise InputError(f"imputer: no training median for '{name}'")
            out[name] = out[name].fillna(median)
        return out


def _require(result: CheckResult) -> CheckResult:
    if not result.passed:
        raise InputError(result.detail)
    return result


def build_feature_table(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    quality: dict[str, Any],
    validation: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Labels joined to features for every cutoff, sorted and checked.

    `validation` is an optional partition of rows; when given, the suspicious-feature check runs on
    it. The check results are recorded in `table.attrs["checks"]`.
    """
    columns = feature_columns(settings, quality)
    data_end = date.fromisoformat(quality["data_end"])
    labels = all_label_rows(con, settings, data_end)
    log_rows("build.labels", len(labels), len(labels))
    parts = []
    for cutoff, rows in labels.groupby("cutoff", sort=True):
        features = compute_features(con, cutoff, settings, columns)
        joined = rows.merge(features, on="player_hash", how="inner")
        log_rows(f"build.features[{cutoff}]", len(rows), len(joined))
        if len(joined) != len(rows):
            raise InputError(f"cutoff {cutoff}: {len(rows) - len(joined)} rows have no features")
        parts.append(joined)
    table = (
        pd.concat(parts, ignore_index=True)
        if parts
        else labels.reindex(columns=["player_hash", "cutoff", "label", *columns])
    )
    table = table.sort_values(["cutoff", "player_hash"], kind="stable").reset_index(drop=True)
    table = table[["player_hash", "cutoff", "label", *columns]]
    _require(check_unique_key(table))
    _require(check_finite(table, columns))
    checks = {
        "unique_key": {"status": "passed", "detail": ""},
        "non_finite": {"status": "passed", "detail": ""},
        "suspicious_feature": {"status": "skipped", "detail": "no validation partition"},
    }
    if validation is not None:
        result = _require(check_suspicious_features(validation, columns, settings))
        checks["suspicious_feature"] = {"status": "passed", "detail": result.detail}
    table.attrs["checks"] = checks
    return table


def write_features_table(con: duckdb.DuckDBPyConnection, table: pd.DataFrame) -> None:
    """Drop and recreate table `features`; missing values are stored as NULL."""
    select = []
    for name in table.columns:
        if name == "cutoff":
            select.append('CAST("cutoff" AS DATE) AS "cutoff"')
        elif is_nullable(name):
            select.append(f'CASE WHEN isnan("{name}") THEN NULL ELSE "{name}" END AS "{name}"')
        else:
            select.append(f'"{name}"')
    frame = table.copy()
    frame.attrs = {}
    frame["cutoff"] = pd.to_datetime(frame["cutoff"])
    con.register("features_df", frame)
    con.execute(f"DROP TABLE IF EXISTS {FEATURES_TABLE}")
    con.execute(
        f"CREATE TABLE {FEATURES_TABLE} AS SELECT {', '.join(select)} FROM features_df "
        "ORDER BY cutoff, player_hash"
    )
    con.unregister("features_df")
    log_rows("build.store", len(table), len(table))


def write_feature_report(
    con: duckdb.DuckDBPyConnection,
    table: pd.DataFrame,
    settings: Settings,
    quality: dict[str, Any],
) -> tuple[Path, dict[str, Any]]:
    """Write reports/feature_report.json: sorted keys, two-space indent, trailing newline."""
    cutoffs = store_cutoffs(con, date.fromisoformat(quality["data_end"]), settings)
    grouped = table.groupby("cutoff")["label"].agg(["size", "sum"])
    per_cutoff = [
        {
            "cutoff": t.isoformat(),
            "rows": int(grouped["size"].get(t, 0)),
            "churned": int(grouped["sum"].get(t, 0)),
        }
        for t in cutoffs
    ]
    report = {
        "activity_days": settings.windows.activity_days,
        "base_rate": round(float(table["label"].mean()), 6) if len(table) else None,
        "checks": table.attrs["checks"],
        "cutoffs": per_cutoff,
        "data_origin": quality["data_origin"],
        "dropped_features": [
            {"feature": name, "reason": reason}
            for name, reason in _dropped(settings, quality).items()
        ],
        "feature_columns": list(feature_columns(settings, quality)),
        "horizon_days": settings.windows.horizon_days,
        "rows_total": len(table),
    }
    out_dir = Path(settings.paths.reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "feature_report.json"
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path, report
