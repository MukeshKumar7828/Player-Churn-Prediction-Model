"""Tests for ingest: UTC, dedupe, drops and flags, anonymisation, CLI exit codes."""

import hashlib
import hmac
import json
import logging
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest
import yaml

from churn.cli import main
from churn.config import settings_from_dict
from churn.errors import InputError
from churn.ingest import (
    hash_player_id,
    ingest_events,
    load_salt,
    read_raw,
    write_store,
)

FIXTURES = Path(__file__).parent / "fixtures"
DEFECTS = FIXTURES / "defects.csv"
EXPECTED = json.loads((FIXTURES / "defects_expected.json").read_text(encoding="utf-8"))
SALT = b"test-salt"
END = date(2026, 3, 31)


def make_settings(tmp_path: Path, input_path: Path = DEFECTS, fmt: str = "csv"):
    return settings_from_dict(
        {
            "simulate": False,
            "ingest": {"input_path": str(input_path), "format": fmt, "data_end_date": "2026-03-31"},
            "paths": {
                "work_dir": str(tmp_path / "work"),
                "reports_dir": str(tmp_path / "reports"),
                "data_record": str(FIXTURES / "data_complete.md"),
            },
        }
    )


def run(tmp_path: Path, path: Path = DEFECTS, fmt: str = "csv"):
    settings = make_settings(tmp_path, path, fmt)
    return ingest_events(read_raw(path, fmt), settings, END, "real", SALT)


def write_csv(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


# ---- seeded defects: exact counts ---------------------------------------------------------------


def test_quality_report_matches_seeded_defects_exactly(tmp_path):
    q = run(tmp_path).quality
    for key, expected in EXPECTED.items():
        assert q[key] == expected, key
    assert q["balance_ok"] is True
    assert q["rows_in"] == q["rows_kept"] + sum(q["dropped"].values())
    assert round(q["invalid_share"], 6) == round(9 / 17, 6)


def test_times_are_utc_and_same_instants_match(tmp_path):
    ev = run(tmp_path).events
    h = hash_player_id("RAWID-2", SALT)
    times = ev[ev["player_hash"] == h]["event_time"].tolist()
    assert times == [datetime(2026, 3, 1, 10, 0), datetime(2026, 3, 1, 10, 0)]


def test_out_of_order_rows_sorted_and_not_counted(tmp_path):
    res = run(tmp_path)
    h = hash_player_id("RAWID-9", SALT)
    times = res.events[res.events["player_hash"] == h]["event_time"].tolist()
    assert times == [datetime(2026, 3, 5, 8, 0), datetime(2026, 3, 5, 9, 0)]
    assert res.events.equals(
        res.events.sort_values(
            ["player_hash", "event_time", "event_type", "duration_s", "outcome"],
            kind="stable",
            na_position="last",
        ).reset_index(drop=True)
    )


def test_future_boundary_is_inclusive_of_end_day(tmp_path):
    ev = run(tmp_path).events
    h = hash_player_id("RAWID-5", SALT)
    assert ev[ev["player_hash"] == h]["event_time"].tolist() == [datetime(2026, 3, 31, 23, 59, 59)]


def test_flagged_durations_are_kept_with_null_value(tmp_path):
    ev = run(tmp_path).events
    flagged = ev[ev["duration_flag"]]
    assert len(flagged) == 3
    assert flagged["duration_s"].isna().all()
    assert (~ev[~ev["duration_flag"]]["duration_s"].isna()).all()


def test_outcome_remapped_to_unknown(tmp_path):
    ev = run(tmp_path).events
    h = hash_player_id("RAWID-8", SALT)
    outcomes = ev[ev["player_hash"] == h].sort_values("event_time")["outcome"].tolist()
    assert outcomes == ["unknown", "win"]


def test_only_known_columns_reach_the_store(tmp_path):
    res = run(tmp_path)
    assert list(res.events.columns) == [
        "player_hash",
        "event_time",
        "event_type",
        "duration_s",
        "duration_flag",
        "outcome",
    ]
    con = write_store(res.events, tmp_path / "work" / "events.duckdb")
    cols = [r[0] for r in con.execute("DESCRIBE events").fetchall()]
    con.close()
    assert "email" not in cols and "chat" not in cols and "player_id" not in cols


# ---- optional columns ---------------------------------------------------------------------------


def _optional_csv(tmp_path: Path, with_duration: int) -> Path:
    rows = []
    for i in range(20):
        dur = "100" if i < with_duration else ""
        rows.append(f"p{i},2026-03-01T10:00:00Z,match,{dur},win")
    return write_csv(
        tmp_path / "opt.csv", "player_id,event_time,event_type,duration_s,outcome", rows
    )


def test_optional_column_kept_at_95_percent(tmp_path):
    q = run(tmp_path, _optional_csv(tmp_path, 19)).quality
    assert q["optional_fields"]["duration_s"] == {"coverage": 0.95, "kept": True}


def test_optional_column_dropped_below_95_percent(tmp_path):
    res = run(tmp_path, _optional_csv(tmp_path, 18))
    assert res.quality["optional_fields"]["duration_s"] == {"coverage": 0.9, "kept": False}
    assert res.events["duration_s"].isna().all()


def test_missing_optional_columns_are_reported_as_dropped(tmp_path):
    p = write_csv(
        tmp_path / "min.csv", "player_id,event_time,event_type", ["a,2026-03-01T10:00:00Z,match"]
    )
    q = run(tmp_path, p).quality
    assert q["optional_fields"]["duration_s"]["kept"] is False
    assert q["optional_fields"]["outcome"]["kept"] is False


# ---- anonymisation ------------------------------------------------------------------------------


def test_hash_is_keyed_and_stable():
    expected = hmac.new(SALT, b"RAWID-1", hashlib.sha256).hexdigest()[:32]
    assert hash_player_id("RAWID-1", SALT) == expected
    assert hash_player_id("RAWID-1", b"other") != expected


def test_no_raw_id_or_extra_column_reaches_any_file_or_log(tmp_path, monkeypatch, caplog):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(yaml.safe_dump(_cfg(tmp_path)))
    monkeypatch.setenv("CHURN_SALT", "test-salt")
    with caplog.at_level(logging.INFO, logger="churn"):
        main(["ingest", "--config", str(cfg)])
    assert "RAWID" not in caplog.text and "@x.com" not in caplog.text
    scanned = 0
    for f in (tmp_path / "work").rglob("*"):
        if f.is_file():
            data = f.read_bytes()
            assert b"RAWID" not in data and b"@x.com" not in data
            scanned += 1
    for f in (tmp_path / "reports").rglob("*"):
        data = f.read_bytes()
        assert b"RAWID" not in data and b"@x.com" not in data
        scanned += 1
    assert scanned >= 3


# ---- parquet equals csv -------------------------------------------------------------------------


def test_parquet_and_csv_give_equal_results(tmp_path):
    pq = tmp_path / "defects.parquet"
    con = duckdb.connect(":memory:")
    con.execute(
        f"COPY (SELECT * FROM read_csv('{DEFECTS.as_posix()}', all_varchar=true)) "
        f"TO '{pq.as_posix()}' (FORMAT PARQUET)"
    )
    con.close()
    csv_q = run(tmp_path).quality
    pq_q = run(tmp_path, pq, "parquet").quality
    assert csv_q == pq_q


# ---- errors -------------------------------------------------------------------------------------


def test_missing_file_is_input_error(tmp_path):
    with pytest.raises(InputError, match="cannot read"):
        read_raw(tmp_path / "nope.csv", "csv")


def test_empty_file_is_input_error(tmp_path):
    p = tmp_path / "empty.csv"
    p.write_bytes(b"")
    with pytest.raises(InputError, match="empty"):
        read_raw(p, "csv")


def test_header_only_file_is_input_error(tmp_path):
    p = write_csv(tmp_path / "h.csv", "player_id,event_time,event_type", [])
    with pytest.raises(InputError, match="no data rows"):
        read_raw(p, "csv")


def test_missing_required_column_names_the_column(tmp_path):
    p = write_csv(tmp_path / "m.csv", "player_id,event_type", ["a,match"])
    with pytest.raises(InputError, match="missing required column 'event_time'"):
        read_raw(p, "csv")


def test_missing_salt_is_input_error_for_real_data(tmp_path, monkeypatch):
    monkeypatch.delenv("CHURN_SALT", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(InputError, match="missing salt"):
        load_salt("real")
    assert load_salt("simulated")  # demo salt allowed for simulated data only


def test_salt_file_is_used(tmp_path, monkeypatch):
    monkeypatch.delenv("CHURN_SALT", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".salt").write_text("from-file\n")
    assert load_salt("real") == b"from-file"


# ---- CLI end to end: exit codes, determinism, data hash ------------------------------------------


def _cfg(tmp_path: Path, input_path: Path = DEFECTS) -> dict:
    return {
        "simulate": False,
        "ingest": {"input_path": str(input_path), "data_end_date": "2026-03-31"},
        "paths": {
            "work_dir": str(tmp_path / "work"),
            "reports_dir": str(tmp_path / "reports"),
            "data_record": str(FIXTURES / "data_complete.md"),
        },
    }


def _run_cli(tmp_path: Path, monkeypatch, input_path: Path = DEFECTS) -> int:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(yaml.safe_dump(_cfg(tmp_path, input_path)))
    monkeypatch.setenv("CHURN_SALT", "test-salt")
    return main(["ingest", "--config", str(cfg)])


def test_gate_failure_exits_3_and_lists_thresholds(tmp_path, monkeypatch, capsys):
    assert _run_cli(tmp_path, monkeypatch) == 3
    err = capsys.readouterr().err
    assert "gate failed: active_players_per_cutoff" in err
    assert (tmp_path / "reports" / "gate_report.json").is_file()
    assert (tmp_path / "reports" / "quality_report.json").is_file()


def test_missing_input_exits_2(tmp_path, monkeypatch, capsys):
    assert _run_cli(tmp_path, monkeypatch, tmp_path / "nope.csv") == 2
    assert "error: cannot read" in capsys.readouterr().err


def test_unknown_config_key_exits_2_before_reading_input(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(yaml.safe_dump({**_cfg(tmp_path), "bogus": 1}))
    monkeypatch.setenv("CHURN_SALT", "test-salt")
    assert main(["ingest", "--config", str(cfg)]) == 2
    assert "error: config: unknown key 'bogus'" in capsys.readouterr().err


def test_two_runs_are_identical(tmp_path, monkeypatch):
    _run_cli(tmp_path, monkeypatch)
    first = {
        p.name: p.read_bytes()
        for p in (tmp_path / "reports").iterdir()
        if not p.name.startswith("run_")
    }
    _run_cli(tmp_path, monkeypatch)
    second = {
        p.name: p.read_bytes()
        for p in (tmp_path / "reports").iterdir()
        if not p.name.startswith("run_")
    }
    assert first == second
    con = duckdb.connect(str(tmp_path / "work" / "events.duckdb"), read_only=True)
    assert con.execute("SELECT count(*) FROM events").fetchone()[0] == 11
    con.close()


def test_data_hash_changes_when_an_event_changes(tmp_path):
    base = run(tmp_path).quality["data_hash"]
    assert base == run(tmp_path).quality["data_hash"]
    changed = tmp_path / "changed.csv"
    changed.write_text(
        DEFECTS.read_text(encoding="utf-8").replace("10:00:00Z,match,600", "10:01:00Z,match,600")
    )
    assert run(tmp_path, changed).quality["data_hash"] != base


def test_quality_report_json_is_sorted(tmp_path, monkeypatch):
    _run_cli(tmp_path, monkeypatch)
    text = (tmp_path / "reports" / "quality_report.json").read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=2) + "\n"
