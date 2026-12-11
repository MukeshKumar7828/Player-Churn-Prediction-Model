"""Eligible player-cutoff rows and the churn label.

A player has a row at cutoff t when they have an event in the activity window. The label is 1 when
they have no event in the outcome window, so an event exactly at t makes it 0. This module builds
the target only; nothing here is a model input.
"""

from __future__ import annotations

from datetime import date

import duckdb
import pandas as pd

from .config import EVENTS_TABLE, Settings
from .windows import activity_window, outcome_window, require_cutoffs

LABEL_COLUMNS = ("player_hash", "cutoff", "label")


def label_rows(con: duckdb.DuckDBPyConnection, cutoff: date, settings: Settings) -> pd.DataFrame:
    """One row per player active at `cutoff`, with the churn label, sorted by player."""
    active = activity_window(cutoff, settings.windows.activity_days)
    outcome = outcome_window(cutoff, settings.windows.horizon_days)
    sql = f"""
        WITH active AS (
            SELECT DISTINCT player_hash FROM {EVENTS_TABLE}
            WHERE event_time >= ? AND event_time < ?
        ), future AS (
            SELECT DISTINCT player_hash FROM {EVENTS_TABLE}
            WHERE event_time >= ? AND event_time < ?
        )
        SELECT a.player_hash, CASE WHEN f.player_hash IS NULL THEN 1 ELSE 0 END AS label
        FROM active a LEFT JOIN future f USING (player_hash)
        ORDER BY a.player_hash
    """
    rows = con.execute(sql, [*active, *outcome]).df()
    rows.insert(1, "cutoff", pd.Series([cutoff] * len(rows), index=rows.index, dtype=object))
    rows["label"] = rows["label"].astype("int64")
    return rows[list(LABEL_COLUMNS)]


def all_label_rows(
    con: duckdb.DuckDBPyConnection, settings: Settings, data_end: date
) -> pd.DataFrame:
    """Label rows for every valid cutoff, sorted by (cutoff, player_hash)."""
    parts = [label_rows(con, t, settings) for t in require_cutoffs(con, data_end, settings)]
    return pd.concat(parts, ignore_index=True)
