"""Time-ordered splits, held-out players, split checks and model inputs (feature 003)."""

import hashlib
import hmac
from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest

from churn.config import settings_from_dict
from churn.errors import InputError
from churn.splits import (
    SPLIT_NAMES,
    assign_cutoffs,
    build_splits,
    check_both_classes,
    check_gap,
    check_heldout_isolated,
    check_one_split_per_row,
    is_heldout,
    load_partitions,
    write_splits_table,
)

SETTINGS = settings_from_dict({"simulate": True})
START = date(2026, 1, 29)
WEEKLY = [START + timedelta(weeks=k) for k in range(12)]


def settings(**split):
    return settings_from_dict({"simulate": True, "split": split})


def by_split(assignment):
    out = {}
    for cutoff, name in sorted(assignment.items()):
        out.setdefault(name, []).append(cutoff)
    return out


# ---- US1: cutoff assignment ---------------------------------------------------------------------


def test_cutoffs_paper_answer_twelve_weekly():
    got = assign_cutoffs(WEEKLY, SETTINGS)
    assert by_split(got) == {
        "train": WEEKLY[0:6],
        "validation": WEEKLY[7:9],
        "test": WEEKLY[10:12],
    }
    assert WEEKLY[6] not in got and WEEKLY[9] not in got


def test_cutoffs_order_of_input_does_not_matter():
    assert assign_cutoffs(list(reversed(WEEKLY)), SETTINGS) == assign_cutoffs(WEEKLY, SETTINGS)


def test_cutoffs_exactly_gap_days_apart_is_kept():
    d = [START + timedelta(days=n) for n in (0, 7, 25, 32, 46, 53, 60, 67)]
    got = by_split(assign_cutoffs(d, SETTINGS))
    assert got["test"] == [d[6], d[7]]
    assert got["validation"] == [d[3], d[4]]  # day 46 is exactly 14 days before day 60
    assert got["train"] == [d[0], d[1]]


def test_cutoffs_one_day_short_of_the_gap_is_dropped():
    d = [START + timedelta(days=n) for n in (0, 7, 25, 32, 47, 53, 60, 67)]
    got = by_split(assign_cutoffs(d, SETTINGS))
    assert got["validation"] == [d[2], d[3]]  # day 47 is 13 days before day 60: dropped
    assert got["train"] == [d[0], d[1]]


def test_cutoffs_more_validation_cutoffs_from_config():
    got = by_split(assign_cutoffs(WEEKLY, settings(val_cutoffs=3)))
    assert got["validation"] == WEEKLY[6:9]
    assert got["train"] == WEEKLY[0:5]


def test_cutoffs_wider_gap_drops_two_per_gap():
    got = assign_cutoffs(WEEKLY, settings(gap_days=21))
    assert by_split(got)["train"] == WEEKLY[0:4]
    assert sorted(set(WEEKLY) - set(got)) == [WEEKLY[4], WEEKLY[5], WEEKLY[8], WEEKLY[9]]


@pytest.mark.parametrize("count", [6, 3])
def test_cutoffs_too_few_stop(count):
    with pytest.raises(InputError, match=f"not enough cutoffs for splits: {count} available, 7"):
        assign_cutoffs(WEEKLY[:count], SETTINGS)


def test_cutoffs_have_no_randomness():
    assert assign_cutoffs(WEEKLY, SETTINGS) == assign_cutoffs(WEEKLY, SETTINGS)


# ---- US2: held-out players ----------------------------------------------------------------------


def test_heldout_matches_hand_computed_hash():
    digest = hmac.new(b"split-heldout:0", b"player-abc", hashlib.sha256).digest()
    u = int.from_bytes(digest[:8], "big") / 2**64
    assert is_heldout("player-abc", 0, 0.2) is (u < 0.2)
    assert is_heldout("player-abc", 0, u + 1e-9) is True
    assert is_heldout("player-abc", 0, u) is False


def test_heldout_share_over_many_players():
    players = [f"p{i:05d}" for i in range(20000)]
    share = sum(is_heldout(p, 0, 0.2) for p in players) / len(players)
    assert abs(share - 0.2) < 0.01
    half = sum(is_heldout(p, 0, 0.5) for p in players) / len(players)
    assert abs(half - 0.5) < 0.02


def test_heldout_seed_changes_the_group_and_is_stable():
    players = [f"p{i:04d}" for i in range(2000)]
    seed0 = {p for p in players if is_heldout(p, 0, 0.2)}
    assert seed0 == {p for p in players if is_heldout(p, 0, 0.2)}
    assert seed0 != {p for p in players if is_heldout(p, 1, 0.2)}
    # The choice for one player does not depend on which other players exist.
    assert {p for p in players[:100] if is_heldout(p, 0, 0.2)} == {
        p for p in seed0 if p in players[:100]
    }


# ---- US3: build_splits on a hand-made feature table --------------------------------------------

PLAYERS = [f"p{i:02d}" for i in range(40)]


def feature_table(drop_cutoff=None):
    rows = [
        {"player_hash": p, "cutoff": c, "label": int((i + k) % 3 == 0), "events_7d": i + k}
        for k, c in enumerate(WEEKLY)
        if c != drop_cutoff
        for i, p in enumerate(PLAYERS)
    ]
    return pd.DataFrame(rows)


QUALITY = {"data_origin": "simulated"}


def feature_report(table=None):
    return {"cutoffs": [{"cutoff": c.isoformat()} for c in WEEKLY]}


def test_build_splits_assigns_rows_as_on_paper():
    table = feature_table()
    assignment, report = build_splits(table, SETTINGS, QUALITY, feature_report())
    held = {p for p in PLAYERS if is_heldout(p, SETTINGS.seeds[0], 0.2)}
    assert 0 < len(held) < len(PLAYERS)
    expected = {}
    for k, c in enumerate(WEEKLY):
        for p in PLAYERS:
            name = {0: "train", 1: "train", 2: "train", 3: "train", 4: "train", 5: "train"}.get(k)
            name = name or {7: "validation", 8: "validation", 10: "test", 11: "test"}.get(k)
            if name is None:
                continue
            if p in held:
                if name != "test":
                    continue
                name = "heldout_test"
            expected[(p, c)] = name
    got = {(r.player_hash, r.cutoff): r.split for r in assignment.itertuples()}
    assert got == expected
    assert list(assignment.columns) == ["player_hash", "cutoff", "split"]
    keys = list(zip(assignment["cutoff"], assignment["player_hash"], strict=True))
    assert keys == sorted(keys)
    assert report["heldout"]["rows_dropped"] == len(held) * 8
    assert report["heldout"]["players"] == len(held)
    assert report["rows_in"] == len(table)
    assert report["rows_out"] == len(assignment)


def test_build_splits_report_fields():
    _, report = build_splits(feature_table(), SETTINGS, QUALITY, feature_report())
    assert set(report) == {
        "checks",
        "config",
        "data_origin",
        "dropped_cutoffs",
        "heldout",
        "rows_in",
        "rows_out",
        "splits",
    }
    assert set(report["splits"]) == set(SPLIT_NAMES)
    assert report["config"] == {
        "gap_days": 14,
        "heldout_player_share": 0.2,
        "seed": 0,
        "test_cutoffs": 2,
        "val_cutoffs": 2,
    }
    assert [d["cutoff"] for d in report["dropped_cutoffs"]] == [
        WEEKLY[6].isoformat(),
        WEEKLY[9].isoformat(),
    ]
    assert report["splits"]["test"]["cutoffs"] == [WEEKLY[10].isoformat(), WEEKLY[11].isoformat()]
    for entry in report["splits"].values():
        assert set(entry) == {"cutoffs", "rows", "players", "churn_rate"}
        assert 0 < entry["churn_rate"] < 1
    assert all(c["status"] == "passed" for c in report["checks"].values())
    assert set(report["checks"]) == {
        "one_split_per_row",
        "gap",
        "heldout_isolated",
        "both_classes",
    }


def test_cutoff_without_rows_still_counts_for_gaps():
    full, _ = build_splits(feature_table(), SETTINGS, QUALITY, feature_report())
    gappy, _ = build_splits(
        feature_table(drop_cutoff=WEEKLY[3]), SETTINGS, QUALITY, feature_report()
    )
    expected = full[full["cutoff"] != WEEKLY[3]].reset_index(drop=True)
    pd.testing.assert_frame_equal(gappy, expected)


def test_one_class_split_stops_the_run():
    table = feature_table()
    table.loc[table["cutoff"].isin(WEEKLY[7:9]), "label"] = 0
    with pytest.raises(InputError, match="split check 'both_classes' failed: .*validation"):
        build_splits(table, SETTINGS, QUALITY, feature_report())


# ---- US3: each check catches a broken assignment ------------------------------------------------


def frame(rows):
    return pd.DataFrame(rows, columns=["player_hash", "cutoff", "split", "label"])


def test_check_one_split_per_row():
    good = frame([("a", WEEKLY[0], "train", 0), ("b", WEEKLY[0], "train", 1)])
    assert check_one_split_per_row(good).passed
    bad = frame([("a", WEEKLY[0], "train", 0), ("a", WEEKLY[0], "validation", 0)])
    result = check_one_split_per_row(bad)
    assert not result.passed and "1 " in result.detail


def test_check_gap():
    ok = frame(
        [
            ("a", WEEKLY[0], "train", 0),
            ("a", WEEKLY[2], "validation", 0),
            ("a", WEEKLY[4], "test", 0),
            ("b", WEEKLY[4], "heldout_test", 1),
        ]
    )
    assert check_gap(ok, 14).passed  # test and heldout_test are one period
    bad = frame([("a", WEEKLY[0], "train", 0), ("a", WEEKLY[1], "validation", 0)])
    result = check_gap(bad, 14)
    assert not result.passed and "7 days" in result.detail


def test_check_heldout_isolated():
    rows = frame([("a", WEEKLY[0], "train", 0), ("h", WEEKLY[4], "heldout_test", 1)])
    assert check_heldout_isolated(rows, {"h"}).passed
    leaked = frame([("h", WEEKLY[0], "train", 0), ("h", WEEKLY[4], "heldout_test", 1)])
    result = check_heldout_isolated(leaked, {"h"})
    assert not result.passed and "1 held-out player" in result.detail


def test_check_both_classes():
    rows = frame(
        [
            ("a", WEEKLY[0], "train", 0),
            ("b", WEEKLY[0], "train", 1),
            ("a", WEEKLY[2], "validation", 0),
        ]
    )
    result = check_both_classes(rows)
    assert not result.passed and "validation" in result.detail


# ---- US3: model inputs --------------------------------------------------------------------------


def store_with_splits():
    table = feature_table()
    table["win_rate_28d"] = [None if i % 4 == 0 else float(i % 10) for i in range(len(table))]
    con = duckdb.connect(":memory:")
    con.register("ft", table)
    con.execute("CREATE TABLE features AS SELECT * FROM ft")
    con.unregister("ft")
    assignment, _ = build_splits(table, SETTINGS, QUALITY, feature_report())
    write_splits_table(con, assignment)
    return con, table, assignment


def test_load_partitions_frames_and_columns():
    con, table, assignment = store_with_splits()
    parts = load_partitions(con, SETTINGS)
    assert parts.columns == ("events_7d", "win_rate_28d")
    sizes = assignment["split"].value_counts()
    for name in SPLIT_NAMES:
        got = getattr(parts, name)
        assert list(got.columns) == ["player_hash", "cutoff", "label", "events_7d", "win_rate_28d"]
        assert len(got) == sizes[name]
        assert not got.isna().any().any()


def test_load_partitions_imputes_with_training_medians_only():
    con, table, assignment = store_with_splits()
    merged = table.merge(assignment, on=["player_hash", "cutoff"])
    train_median = merged.loc[merged["split"] == "train", "win_rate_28d"].median()
    # A validation value far from the training values must not move the median.
    con.execute("UPDATE features SET win_rate_28d = 1000 WHERE cutoff = ?", [WEEKLY[7]])
    parts = load_partitions(con, SETTINGS)
    assert parts.imputer.medians["win_rate_28d"] == train_median


def test_load_partitions_needs_the_splits_table():
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE features (player_hash VARCHAR, cutoff DATE, label INTEGER)")
    with pytest.raises(InputError, match="run 'churn split' first"):
        load_partitions(con, SETTINGS)


def test_read_features_missing_or_empty():
    from churn.splits import read_features

    con = duckdb.connect(":memory:")
    report = {"feature_columns": ["events_7d"], "rows_total": 1}
    with pytest.raises(InputError, match="run 'churn build' first"):
        read_features(con, report)
    con.execute("CREATE TABLE features (player_hash VARCHAR, cutoff DATE, label INTEGER)")
    with pytest.raises(InputError, match="run 'churn build' first"):
        read_features(con, report)


def test_read_features_differs_from_its_report():
    from churn.splits import read_features

    con, table, _ = store_with_splits()
    columns = ["events_7d", "win_rate_28d"]
    assert len(read_features(con, {"feature_columns": columns, "rows_total": len(table)}))
    with pytest.raises(InputError, match="run 'churn build' again"):
        read_features(con, {"feature_columns": columns, "rows_total": len(table) + 1})
    with pytest.raises(InputError, match="run 'churn build' again"):
        read_features(con, {"feature_columns": ["events_7d"], "rows_total": len(table)})
