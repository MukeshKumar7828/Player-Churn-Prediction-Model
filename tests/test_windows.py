"""Tests for the shared cutoff schedule and window boundaries."""

from datetime import date, datetime

import pytest

from churn.config import settings_from_dict
from churn.errors import InputError
from churn.windows import (
    activity_window,
    cutoff_schedule,
    outcome_window,
    require_cutoffs,
    store_cutoffs,
)
from helpers import make_events_con

SETTINGS = settings_from_dict({"simulate": True})


def test_schedule_first_and_last_cutoff():
    cuts = cutoff_schedule(date(2026, 1, 1), date(2026, 4, 30), 28, 14, 7)
    assert cuts[0] == date(2026, 1, 29)
    assert cuts[-1] == date(2026, 4, 16)
    assert len(cuts) == 12


def test_schedule_empty_when_span_too_short():
    assert cutoff_schedule(date(2026, 1, 1), date(2026, 2, 9), 28, 14, 7) == []


def test_activity_window_is_half_open_before_cutoff():
    assert activity_window(date(2026, 2, 1), 28) == (datetime(2026, 1, 4), datetime(2026, 2, 1))


def test_outcome_window_starts_at_cutoff():
    assert outcome_window(date(2026, 2, 1), 14) == (datetime(2026, 2, 1), datetime(2026, 2, 15))


def test_store_cutoffs_reads_earliest_event_date():
    con = make_events_con([("a", datetime(2026, 1, 1, 18)), ("b", datetime(2026, 3, 1))])
    cuts = store_cutoffs(con, date(2026, 4, 30), SETTINGS)
    assert cuts[0] == date(2026, 1, 29)
    assert len(cuts) == 12


def test_store_cutoffs_empty_store():
    assert store_cutoffs(make_events_con([]), date(2026, 4, 30), SETTINGS) == []


def test_require_cutoffs_names_span_and_minimum():
    con = make_events_con([("a", datetime(2026, 1, 1))])
    with pytest.raises(InputError, match="data spans 10 days, needs at least 42"):
        require_cutoffs(con, date(2026, 1, 10), SETTINGS)
