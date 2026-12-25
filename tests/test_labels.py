"""Churn label and eligible rows, with answers worked out on paper (SC-001)."""

from datetime import date, datetime, timedelta

import pytest

from churn.config import settings_from_dict
from churn.errors import InputError
from churn.labels import all_label_rows, label_rows
from helpers import make_events_con

SETTINGS = settings_from_dict({"simulate": True})
CUT = date(2026, 3, 1)
T = datetime(2026, 3, 1)


def day(offset: float) -> datetime:
    return T + timedelta(days=offset)


def labels_for(rows, settings=SETTINGS) -> dict:
    out = label_rows(make_events_con(rows), CUT, settings)
    return dict(zip(out["player_hash"], out["label"], strict=True))


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([day(-29)], None),  # not active: no row
        ([day(-28)], 1),  # active at the window start, no later event
        ([day(-1), day(0)], 0),  # an event exactly at t belongs to the outcome window
        ([day(-1), day(13)], 0),
        ([day(-1), day(14) - timedelta(seconds=1)], 0),
        ([day(-1), day(14)], 1),  # exactly t + horizon does not count
        ([day(-1)], 1),
        ([day(0)], None),  # first event at the cutoff: no row
        ([day(3)], None),
    ],
)
def test_boundary_cases(events, expected):
    result = labels_for([("p", when) for when in events])
    assert result == ({} if expected is None else {"p": expected})


def test_no_active_players_gives_empty_frame():
    out = label_rows(make_events_con([("p", day(5))]), CUT, SETTINGS)
    assert list(out.columns) == ["player_hash", "cutoff", "label"]
    assert out.empty


@pytest.mark.parametrize(("horizon", "label"), [(7, 1), (14, 0), (30, 0)])
def test_horizon_comes_from_config(horizon, label):
    settings = settings_from_dict(
        {
            "simulate": True,
            "windows": {"horizon_days": horizon},
            "split": {"gap_days": max(14, horizon)},
        }
    )
    assert labels_for([("p", day(-1)), ("p", day(10))], settings) == {"p": label}


def _span_rows():
    start = datetime(2026, 1, 1, 12)
    return [(p, start + timedelta(days=d)) for p in ("b", "a") for d in range(0, 120, 10)]


def test_all_rows_sorted_and_unique():
    rows = all_label_rows(make_events_con(_span_rows()), SETTINGS, date(2026, 4, 30))
    assert not rows.duplicated(["player_hash", "cutoff"]).any()
    keys = list(zip(rows["cutoff"], rows["player_hash"], strict=True))
    assert keys == sorted(keys)
    assert rows["cutoff"].nunique() == 12


@pytest.mark.parametrize(
    ("horizon", "last"),
    [(7, date(2026, 4, 23)), (14, date(2026, 4, 16)), (30, date(2026, 3, 26))],
)
def test_last_cutoff_follows_horizon(horizon, last):
    settings = settings_from_dict(
        {
            "simulate": True,
            "windows": {"horizon_days": horizon},
            "split": {"gap_days": max(14, horizon)},
        }
    )
    rows = all_label_rows(make_events_con(_span_rows()), settings, date(2026, 4, 30))
    assert rows["cutoff"].max() == last


def test_all_rows_requires_a_cutoff():
    con = make_events_con([("p", datetime(2026, 1, 1))])
    with pytest.raises(InputError, match="no valid cutoffs"):
        all_label_rows(con, SETTINGS, date(2026, 1, 5))
