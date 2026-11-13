"""Tests for the data gate: cutoffs, counts, the five checks, licence parsing, exit codes."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from churn.cli import decide_exit
from churn.config import settings_from_dict
from churn.gate import (
    CHECK_NAMES,
    CutoffCount,
    LicenceResult,
    build_checks,
    check_licence,
    count_active_and_churned,
    cutoff_schedule,
    evaluate_gate,
    failure_lines,
    format_gate,
    write_gate_report,
)

FIXTURES = Path(__file__).parent / "fixtures"
SETTINGS = settings_from_dict(
    {"simulate": False, "ingest": {"input_path": "x.csv", "data_end_date": "2026-09-30"}}
)
OK_LICENCE = LicenceResult(True, "")


def make_con(rows: list[tuple[str, datetime]]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE events (player_hash VARCHAR, event_time TIMESTAMP)")
    con.executemany("INSERT INTO events VALUES (?, ?)", rows)
    return con


def counts(n: int, active: int = 6000, churned: int = 1800) -> list[CutoffCount]:
    start = date(2026, 2, 1)
    return [CutoffCount(start + timedelta(days=7 * i), active, churned) for i in range(n)]


def checks_by_name(cs: list[CutoffCount], invalid: float = 0.0, licence=OK_LICENCE) -> dict:
    return {c["name"]: c for c in build_checks(cs, invalid, licence, SETTINGS)}


# ---- cutoff schedule ---------------------------------------------------------------------------


def test_schedule_first_last_and_cadence():
    cuts = cutoff_schedule(date(2026, 1, 1), date(2026, 4, 30), 28, 14, 7)
    assert cuts[0] == date(2026, 1, 29)
    assert cuts[-1] == date(2026, 4, 16)
    assert len(cuts) == 12
    assert all((b - a).days == 7 for a, b in zip(cuts, cuts[1:], strict=False))


def test_schedule_last_cutoff_boundary_is_included():
    # end date inclusive: end = Apr 29 -> following midnight Apr 30, minus 14 days = Apr 16
    assert cutoff_schedule(date(2026, 1, 1), date(2026, 4, 29), 28, 14, 7)[-1] == date(2026, 4, 16)
    # one day earlier drops that cutoff
    assert cutoff_schedule(date(2026, 1, 1), date(2026, 4, 28), 28, 14, 7)[-1] == date(2026, 4, 9)


def test_schedule_empty_when_span_too_short():
    assert cutoff_schedule(date(2026, 1, 1), date(2026, 1, 20), 28, 14, 7) == []


def test_schedule_respects_config_windows():
    cuts = cutoff_schedule(date(2026, 1, 1), date(2026, 4, 30), 28, 7, 7)
    assert cuts[-1] == date(2026, 4, 23)


# ---- active / churn counts on boundary events -------------------------------------------------


def test_active_and_churn_counts_with_boundary_events():
    t = datetime(2026, 2, 1)
    d = timedelta(days=1)
    con = make_con(
        [
            ("A", t - 28 * d),  # exactly t-28d: active; nothing after -> churned
            ("B", t - 29 * d),  # t-29d: not active
            ("C", t - d),
            ("C", t),  # event exactly at t belongs to the label window -> not churned
            ("D", t - d),
            ("D", t + 13 * d),  # inside the 14-day window -> not churned
            ("E", t - d),
            ("E", t + 14 * d),  # exactly t+14d: window is half-open -> churned
            ("F", t),  # only an event at t: not active at t
        ]
    )
    assert count_active_and_churned(con, date(2026, 2, 1), 28, 14) == (4, 2)


def test_horizon_comes_from_config():
    t = datetime(2026, 2, 1)
    con = make_con([("A", t - timedelta(days=1)), ("A", t + timedelta(days=10))])
    assert count_active_and_churned(con, date(2026, 2, 1), 28, 14) == (1, 0)
    assert count_active_and_churned(con, date(2026, 2, 1), 28, 7) == (1, 1)


# ---- the five checks --------------------------------------------------------------------------


def test_all_five_checks_listed_in_order_and_pass():
    checks = build_checks(counts(12), 0.0, OK_LICENCE, SETTINGS)
    assert [c["name"] for c in checks] == list(CHECK_NAMES)
    assert all(c["status"] == "PASS" and c["reason"] == "" for c in checks)


def test_active_players_uses_minimum_and_names_worst_cutoff():
    cs = counts(12)
    cs[3] = CutoffCount(cs[3].cutoff, 4200, 1000)
    c = checks_by_name(cs)["active_players_per_cutoff"]
    assert c["status"] == "FAIL" and c["measured"] == 4200 and c["limit"] == 5000
    assert str(cs[3].cutoff) in c["reason"] and "4200" in c["reason"] and "5000" in c["reason"]


def test_active_players_exactly_at_minimum_passes():
    cs = [CutoffCount(c.cutoff, 5000, 1500) for c in counts(12)]
    assert checks_by_name(cs)["active_players_per_cutoff"]["status"] == "PASS"


def test_cutoff_count_boundary():
    assert checks_by_name(counts(10))["weekly_cutoffs"]["status"] == "PASS"
    c = checks_by_name(counts(9))["weekly_cutoffs"]
    assert c["status"] == "FAIL" and c["measured"] == 9 and c["limit"] == 10


@pytest.mark.parametrize(
    ("churned", "expected"), [(5, "PASS"), (80, "PASS"), (4, "FAIL"), (81, "FAIL")]
)
def test_churn_rate_bounds_are_inclusive(churned, expected):
    cs = [CutoffCount(c.cutoff, 100, churned) for c in counts(12)]
    assert checks_by_name(cs)["churn_rate"]["status"] == expected


def test_churn_rate_undefined_without_active_players():
    c = checks_by_name([])["churn_rate"]
    assert c["status"] == "FAIL" and c["measured"] is None


def test_invalid_share_limit_is_strictly_below():
    assert checks_by_name(counts(12), invalid=0.0499)["invalid_event_share"]["status"] == "PASS"
    c = checks_by_name(counts(12), invalid=0.05)["invalid_event_share"]
    assert c["status"] == "FAIL" and c["limit"] == 0.05


def test_licence_failure_is_reported():
    lic = LicenceResult(False, "licence record incomplete: Terms link is empty")
    c = checks_by_name(counts(12), licence=lic)["licence_recorded"]
    assert c["status"] == "FAIL" and "Terms link" in c["reason"]


def test_no_cutoffs_fails_active_and_cutoff_checks():
    cs = checks_by_name([])
    assert cs["active_players_per_cutoff"]["status"] == "FAIL"
    assert cs["weekly_cutoffs"]["status"] == "FAIL"


# ---- licence parsing --------------------------------------------------------------------------


def test_licence_complete():
    assert check_licence(FIXTURES / "data_complete.md").ok


@pytest.mark.parametrize(
    ("name", "needle"),
    [
        ("data_empty_field.md", "Terms link"),
        ("data_placeholder.md", "Source"),
        ("data_missing_section.md", "Licence record"),
        ("data_bad_date.md", "Date read"),
    ],
)
def test_licence_incomplete_variants(name, needle):
    r = check_licence(FIXTURES / name)
    assert not r.ok and needle in r.reason


def test_licence_missing_file():
    r = check_licence(FIXTURES / "nope.md")
    assert not r.ok and "cannot read" in r.reason


# ---- end to end on a small table ---------------------------------------------------------------


def small_table() -> duckdb.DuckDBPyConnection:
    rows = []
    start = datetime(2026, 1, 1, 12)
    for p in range(15):
        last_day = 99 if p < 10 else 40
        rows += [(f"p{p}", start + timedelta(days=d)) for d in range(last_day + 1)]
    return make_con(rows)


def test_evaluate_gate_on_small_table():
    cfg = settings_from_dict(
        {
            "simulate": False,
            "gate": {"min_active_players": 10, "min_cutoffs": 5},
            "ingest": {"input_path": "x", "data_end_date": "2026-04-10"},
            "paths": {"data_record": str(FIXTURES / "data_complete.md")},
        }
    )
    quality = {"data_origin": "real", "data_end": "2026-04-10", "invalid_share": 0.0}
    result = evaluate_gate(small_table(), quality, cfg)
    got = [(c["cutoff"], c["active_players"], c["churned"]) for c in result.report["cutoffs"]]
    assert got == [
        ("2026-01-29", 15, 0),
        ("2026-02-05", 15, 0),
        ("2026-02-12", 15, 5),
        ("2026-02-19", 15, 5),
        ("2026-02-26", 15, 5),
        ("2026-03-05", 15, 5),
        ("2026-03-12", 10, 0),
        ("2026-03-19", 10, 0),
        ("2026-03-26", 10, 0),
    ]
    assert result.passed and result.report["overall"] == "pass"
    rate = next(c for c in result.report["checks"] if c["name"] == "churn_rate")["measured"]
    assert rate == round(20 / 120, 6)


def test_simulated_origin_licence_not_applicable_and_override():
    cfg = settings_from_dict({"simulate": True})  # default thresholds: the tiny table fails
    quality = {"data_origin": "simulated", "data_end": "2026-04-10", "invalid_share": 0.0}
    result = evaluate_gate(small_table(), quality, cfg)
    lic = next(c for c in result.report["checks"] if c["name"] == "licence_recorded")
    assert lic["status"] == "PASS" and lic["measured"] == "n/a"
    assert "not applicable: simulated data" in lic["reason"]
    assert not result.passed and result.report["simulate_override"] is True
    assert result.report["data_origin"] == "simulated"
    assert "SIMULATED" in format_gate(result)


# ---- exit codes -------------------------------------------------------------------------------


def _result(passed: bool):
    cfg = settings_from_dict(
        {"simulate": False, "ingest": {"input_path": "x", "data_end_date": "2026-04-10"}}
    )
    quality = {"data_origin": "real", "data_end": "2026-04-10", "invalid_share": 0.0}
    cfg2 = settings_from_dict(
        {
            "simulate": False,
            "gate": {"min_active_players": 10 if passed else 5000, "min_cutoffs": 5},
            "ingest": {"input_path": "x", "data_end_date": "2026-04-10"},
            "paths": {"data_record": str(FIXTURES / "data_complete.md")},
        }
    )
    del cfg
    return evaluate_gate(small_table(), quality, cfg2)


def test_decide_exit():
    assert decide_exit(_result(True), simulate=False) == 0
    assert decide_exit(_result(False), simulate=False) == 3
    assert decide_exit(_result(False), simulate=True) == 0


def test_failure_lines_and_console_output():
    result = _result(False)
    lines = failure_lines(result)
    assert any(line.startswith("gate failed: active_players_per_cutoff measured") for line in lines)
    text = format_gate(result)
    assert "FAIL" in text and "Overall: FAIL" in text and "SIMULATED" not in text


# ---- report file ------------------------------------------------------------------------------


def test_report_json_is_deterministic_and_sorted(tmp_path: Path):
    result = _result(True)
    p1 = write_gate_report(result, tmp_path / "a")
    p2 = write_gate_report(result, tmp_path / "b")
    assert p1.read_bytes() == p2.read_bytes()
    text = p1.read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=2) + "\n"
    assert p1.name == "gate_report.json"
