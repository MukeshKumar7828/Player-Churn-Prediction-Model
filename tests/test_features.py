"""Features checked against a hand-computed log (SC-002) and the training-only imputer."""

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from churn.config import settings_from_dict
from churn.errors import InputError
from churn.features import (
    Imputer,
    build_feature_table,
    compute_features,
    feature_columns,
    history_before,
)
from helpers import make_events_con

SETTINGS = settings_from_dict({"simulate": True})
KEPT = {"optional_fields": {"duration_s": {"kept": True}, "outcome": {"kept": True}}}
COLUMNS = feature_columns(SETTINGS, KEPT)
CUT = date(2026, 3, 2)  # a Monday
T = datetime(2026, 3, 2)

DEFAULT_NAMES = (
    "days_since_last_event",
    "days_since_first_event_in_window",
    "events_7d",
    "events_14d",
    "events_28d",
    "active_days_28d",
    "trend_7_vs_prev_21",
    "gap_max_28d",
    "mean_duration_28d",
    "weekend_share_28d",
    "win_rate_28d",
    "tenure_days",
    "low_history",
    "duration_missing",
    "outcome_missing",
    "tenure_censored",
)


def day(offset: float) -> datetime:
    return T + timedelta(days=offset)


LOG = [
    # many: events at -28, -14, -7, -2 (Saturday), -1 (Sunday), -1 again later that day, and old
    ("many", day(-40), 100, "win"),
    ("many", day(-28), 600, "win"),  # Monday, included in the 28-day window
    ("many", day(-14), None, "loss"),  # Monday, included in the 14-day window
    ("many", day(-7), 1200, "unknown"),  # Monday, included in the 7-day window
    ("many", day(-2), 300, "win"),  # Saturday
    ("many", day(-1), None, None),  # Sunday
    ("many", day(-0.5), None, None),  # Sunday
    ("many", day(0), 9999, "loss"),  # at the cutoff: invisible
    # single: one event, no duration, no decided match
    ("single", day(-10)),
    # simultaneous: two events at the same instant
    ("twin", day(-3), 100, "loss"),
    ("twin", day(-3), 200, "loss"),
    # first event on the data start date (the earliest date in the log)
    ("old", day(-60)),
    ("old", day(-5), 50, "win"),
    # not active at the cutoff
    ("gone", day(-29)),
]


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    return compute_features(make_events_con(LOG), CUT, SETTINGS, COLUMNS).set_index("player_hash")


def test_only_active_players(table):
    assert list(table.index) == ["many", "old", "single", "twin"]
    assert tuple(table.columns) == COLUMNS


def test_player_with_many_events(table):
    expected = {
        "days_since_last_event": 0.5,
        "days_since_first_event_in_window": 28,
        "events_7d": 4,
        "events_14d": 5,
        "events_28d": 6,
        "active_days_28d": 5,
        "trend_7_vs_prev_21": 4 / 7 - 2 / 21,
        "gap_max_28d": 14,
        "mean_duration_28d": (600 + 1200 + 300) / 3,
        "weekend_share_28d": 3 / 6,
        "win_rate_28d": 2 / 3,
        "tenure_days": 40,
        "low_history": 0,
        "duration_missing": 0,
        "outcome_missing": 0,
        "tenure_censored": 0,
    }
    for name, value in expected.items():
        assert table.loc["many", name] == pytest.approx(value), name


def test_single_event_player(table):
    row = table.loc["single"]
    assert row["low_history"] == 1
    assert row["gap_max_28d"] == 0
    assert row["events_7d"] == 0
    assert row["trend_7_vs_prev_21"] == pytest.approx(-1 / 21)
    assert np.isnan(row["mean_duration_28d"])
    assert np.isnan(row["win_rate_28d"])
    assert row["duration_missing"] == 1
    assert row["outcome_missing"] == 1
    assert row["weekend_share_28d"] == 0  # 2026-02-20 is a Friday
    assert row["tenure_censored"] == 0


def test_same_timestamp_events_all_count_on_one_day(table):
    row = table.loc["twin"]
    assert row["events_7d"] == 2
    assert row["active_days_28d"] == 1
    assert row["gap_max_28d"] == 0
    assert row["low_history"] == 0
    assert row["mean_duration_28d"] == pytest.approx(150)
    assert row["win_rate_28d"] == 0


def test_tenure_censored_at_data_start(table):
    row = table.loc["old"]
    assert row["tenure_days"] == 60
    assert row["tenure_censored"] == 1
    assert row["events_28d"] == 1


def test_default_names_and_order():
    assert COLUMNS == DEFAULT_NAMES


def test_names_follow_config():
    settings = settings_from_dict(
        {"simulate": True, "windows": {"activity_days": 21, "feature_days": [7, 14, 21]}}
    )
    names = feature_columns(settings, KEPT)
    assert "events_21d" in names and "events_28d" not in names
    assert "trend_7_vs_prev_14" in names
    assert "active_days_21d" in names
    out = compute_features(make_events_con(LOG), CUT, settings, names)
    assert tuple(out.columns) == ("player_hash", *names)


@pytest.mark.parametrize(
    ("duration", "outcome", "gone"),
    [
        (False, True, {"mean_duration_28d", "duration_missing"}),
        (True, False, {"win_rate_28d", "outcome_missing"}),
    ],
)
def test_optional_columns_dropped(duration, outcome, gone):
    quality = {"optional_fields": {"duration_s": {"kept": duration}, "outcome": {"kept": outcome}}}
    names = feature_columns(SETTINGS, quality)
    assert set(DEFAULT_NAMES) - set(names) == gone
    assert names == tuple(n for n in DEFAULT_NAMES if n not in gone)
    out = compute_features(make_events_con(LOG), CUT, SETTINGS, names)
    assert tuple(out.columns) == ("player_hash", *names)


def test_history_filter_is_strict():
    con = make_events_con(LOG)
    latest = con.execute(f"SELECT max(event_time) FROM {history_before(CUT)}").fetchone()[0]
    assert latest < T
    assert "event_time < TIMESTAMP" in history_before(CUT)


def test_feature_sql_reads_events_only_through_history_before():
    from churn import features

    queries: list[str] = []
    real = make_events_con(LOG)

    class Spy:
        def execute(self, sql, *args):
            queries.append(sql)
            return real.execute(sql, *args)

    features.compute_features(Spy(), CUT, SETTINGS, COLUMNS)
    assert queries
    for sql in queries:
        assert history_before(CUT) in sql
        assert "events" not in sql.replace(history_before(CUT), "").replace("events_", "")


def test_build_table_joins_labels_and_orders_columns():
    quality = {**KEPT, "data_end": "2026-04-30"}
    table = build_feature_table(make_events_con(LOG), SETTINGS, quality)
    assert tuple(table.columns) == ("player_hash", "cutoff", "label", *COLUMNS)
    keys = list(zip(table["cutoff"], table["player_hash"], strict=True))
    assert keys == sorted(keys)


# ---- imputer -----------------------------------------------------------------------------------


def _rows(durations, wins) -> pd.DataFrame:
    return pd.DataFrame({"mean_duration_28d": durations, "win_rate_28d": wins, "events_7d": 1})


def test_imputer_uses_only_training_rows():
    train = _rows([10.0, np.nan, 30.0], [0.2, 0.4, np.nan])
    other = _rows([np.nan, 1000.0], [np.nan, 0.9])
    out = Imputer().fit(train).apply(other)
    assert list(out["mean_duration_28d"]) == [20.0, 1000.0]
    assert list(out["win_rate_28d"]) == [pytest.approx(0.3), 0.9]
    assert np.isnan(other["mean_duration_28d"].iloc[0])  # input not modified
    assert not out.isna().any().any()


def test_imputer_raises_when_median_undefined():
    train = _rows([np.nan, np.nan], [0.2, 0.4])
    with pytest.raises(InputError, match="mean_duration_28d"):
        Imputer().fit(train).apply(_rows([np.nan], [0.1]))


def test_imputer_ignores_dropped_columns():
    train = pd.DataFrame({"events_7d": [1, 2]})
    assert Imputer().fit(train).apply(train).equals(train)


def test_imputer_must_be_fitted():
    with pytest.raises(InputError, match="fit"):
        Imputer().apply(_rows([1.0], [1.0]))
