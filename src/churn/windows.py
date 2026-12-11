"""Cutoff schedule and window boundaries shared by the gate, the labels and the features.

A cutoff t is a UTC midnight. The activity window is [t - A, t) and the outcome window is
[t, t + H). All lengths come from config.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import duckdb

from .config import EVENTS_TABLE, Settings
from .errors import InputError


def cutoff_schedule(
    data_start: date, data_end: date, activity_days: int, horizon_days: int, cadence_days: int
) -> list[date]:
    """Weekly cutoffs: first one activity window after the data start, last one with a full horizon.

    data_end is inclusive, so the data ends at the following midnight.
    """
    first = data_start + timedelta(days=activity_days)
    last = data_end + timedelta(days=1) - timedelta(days=horizon_days)
    cutoffs: list[date] = []
    t = first
    while t <= last:
        cutoffs.append(t)
        t += timedelta(days=cadence_days)
    return cutoffs


def activity_window(cutoff: date, activity_days: int) -> tuple[datetime, datetime]:
    """Half-open [start, end) window that makes a player active at the cutoff."""
    t = datetime.combine(cutoff, time.min)
    return t - timedelta(days=activity_days), t


def outcome_window(cutoff: date, horizon_days: int) -> tuple[datetime, datetime]:
    """Half-open [start, end) window that decides the churn label."""
    t = datetime.combine(cutoff, time.min)
    return t, t + timedelta(days=horizon_days)


def _first_event_date(con: duckdb.DuckDBPyConnection) -> date | None:
    first = con.execute(f"SELECT min(event_time) FROM {EVENTS_TABLE}").fetchone()[0]
    return None if first is None else first.date()


def store_cutoffs(con: duckdb.DuckDBPyConnection, data_end: date, settings: Settings) -> list[date]:
    """The cutoff schedule for the events in the store; empty when there are no events."""
    start = _first_event_date(con)
    if start is None:
        return []
    return cutoff_schedule(
        start,
        data_end,
        settings.windows.activity_days,
        settings.windows.horizon_days,
        settings.cutoffs.cadence_days,
    )


def require_cutoffs(
    con: duckdb.DuckDBPyConnection, data_end: date, settings: Settings
) -> list[date]:
    """Like store_cutoffs, but stop with the data span when no cutoff is possible."""
    cutoffs = store_cutoffs(con, data_end, settings)
    if cutoffs:
        return cutoffs
    start = _first_event_date(con)
    span = 0 if start is None else (data_end - start).days + 1
    needed = settings.windows.activity_days + settings.windows.horizon_days
    raise InputError(f"no valid cutoffs: data spans {span} days, needs at least {needed}")
