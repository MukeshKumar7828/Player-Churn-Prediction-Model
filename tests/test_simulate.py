"""Tests for the labeled simulator: determinism, format, structure, simulated end-to-end run."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml

from churn.cli import main
from churn.config import settings_from_dict
from churn.gate import compute_cutoff_counts
from churn.ingest import DEMO_SALT, ingest_events, read_raw, write_store
from churn.simulate import generate_events, write_simulated_events

START = date(2026, 1, 1)


def sim_settings(tmp_path: Path, players: int = 400, seeds=(0, 1, 2, 3, 4), **gate):
    return settings_from_dict(
        {
            "simulate": True,
            "seeds": list(seeds),
            "gate": {"min_active_players": 50, **gate},
            "simulator": {
                "players": players,
                "days": 120,
                "start_date": "2026-01-01",
                "target_churn_rate": 0.3,
            },
            "paths": {
                "work_dir": str(tmp_path / "work"),
                "reports_dir": str(tmp_path / "reports"),
                "data_record": str(tmp_path / "missing_DATA.md"),
                "simulated_dir": str(tmp_path / "sim"),
            },
        }
    )


def test_same_config_and_seed_give_identical_events(tmp_path):
    s = sim_settings(tmp_path)
    assert generate_events(s).equals(generate_events(s))


def test_different_seed_gives_different_events(tmp_path):
    a = generate_events(sim_settings(tmp_path))
    b = generate_events(sim_settings(tmp_path, seeds=(1, 2, 3)))
    assert not a.equals(b)


def test_output_is_raw_format_with_sim_ids(tmp_path):
    s = sim_settings(tmp_path)
    df = generate_events(s)
    assert list(df.columns) == ["player_id", "event_time", "event_type", "duration_s", "outcome"]
    assert df["player_id"].str.startswith("sim_").all()
    assert set(df["event_type"]) <= {"match", "session"}
    parsed = pd.to_datetime(df["event_time"], utc=True, format="ISO8601")
    assert parsed.min() >= pd.Timestamp("2026-01-01", tz="UTC")
    assert parsed.max() < pd.Timestamp("2026-05-01", tz="UTC")


def test_simulated_output_passes_ingest_with_no_unexpected_drops(tmp_path):
    s = sim_settings(tmp_path)
    path, end = write_simulated_events(s)
    assert end == date(2026, 4, 30)
    q = ingest_events(read_raw(path, "csv"), s, end, "simulated", DEMO_SALT).quality
    assert all(v == 0 for v in q["dropped"].values())
    assert all(v == 0 for v in q["flagged"].values())
    assert q["invalid_share"] == 0 and q["balance_ok"] is True
    assert q["data_origin"] == "simulated"


def test_sidecar_note_marks_the_data_as_synthetic(tmp_path):
    path, _ = write_simulated_events(sim_settings(tmp_path))
    note = (path.parent / "SIMULATED.txt").read_text(encoding="utf-8")
    assert "simulated" in note.lower() and "synthetic" in note.lower()


def test_churn_rate_is_near_the_target(tmp_path):
    s = sim_settings(tmp_path)
    path, end = write_simulated_events(s)
    res = ingest_events(read_raw(path, "csv"), s, end, "simulated", DEMO_SALT)
    con = write_store(res.events, tmp_path / "work" / "events.duckdb")
    counts = compute_cutoff_counts(con, end, s)
    con.close()
    rate = sum(c.churned for c in counts) / sum(c.active_players for c in counts)
    assert abs(rate - 0.3) < 0.03
    assert len(counts) == 12


def test_recent_inactivity_predicts_churn(tmp_path):
    s = sim_settings(tmp_path, players=1500)
    df = generate_events(s)
    df["t"] = pd.to_datetime(df["event_time"], utc=True, format="ISO8601").dt.tz_localize(None)
    cutoff = datetime.combine(START + timedelta(days=63), datetime.min.time())
    d = timedelta(days=1)
    active = set(df[(df.t >= cutoff - 28 * d) & (df.t < cutoff)]["player_id"])
    recent = set(df[(df.t >= cutoff - 7 * d) & (df.t < cutoff)]["player_id"])
    future = set(df[(df.t >= cutoff) & (df.t < cutoff + 14 * d)]["player_id"])
    quiet = active - recent
    busy = active & recent
    quiet_rate = len(quiet - future) / len(quiet)
    busy_rate = len(busy - future) / len(busy)
    assert len(quiet) > 30 and quiet_rate > busy_rate + 0.1


def _write_cfg(tmp_path: Path, **gate) -> Path:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "simulate": True,
                "gate": gate,
                "simulator": {
                    "players": 400,
                    "days": 120,
                    "start_date": "2026-01-01",
                    "target_churn_rate": 0.3,
                },
                "paths": {
                    "work_dir": str(tmp_path / "work"),
                    "reports_dir": str(tmp_path / "reports"),
                    "data_record": str(tmp_path / "missing_DATA.md"),
                    "simulated_dir": str(tmp_path / "sim"),
                },
            }
        )
    )
    return cfg


def test_end_to_end_simulated_run_passes_and_is_labeled(tmp_path, capsys):
    cfg = _write_cfg(tmp_path, min_active_players=50)
    assert main(["ingest", "--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "SIMULATED" in out and "Overall: PASS" in out
    gate = json.loads((tmp_path / "reports" / "gate_report.json").read_text())
    quality = json.loads((tmp_path / "reports" / "quality_report.json").read_text())
    assert gate["data_origin"] == quality["data_origin"] == "simulated"
    licence = next(c for c in gate["checks"] if c["name"] == "licence_recorded")
    assert licence["status"] == "PASS" and licence["measured"] == "n/a"
    assert "not applicable: simulated data" in licence["reason"]


def test_failed_gate_is_tolerated_for_simulated_data(tmp_path, capsys):
    cfg = _write_cfg(tmp_path)  # default thresholds: 400 players cannot reach 5000 active
    assert main(["ingest", "--config", str(cfg)]) == 0
    captured = capsys.readouterr()
    assert "Overall: FAIL" in captured.out and "gate failed:" in captured.err
    gate = json.loads((tmp_path / "reports" / "gate_report.json").read_text())
    assert gate["overall"] == "fail" and gate["simulate_override"] is True


def test_two_simulated_runs_produce_identical_reports(tmp_path):
    cfg = _write_cfg(tmp_path, min_active_players=50)
    main(["ingest", "--config", str(cfg)])
    first = {
        p.name: p.read_bytes()
        for p in (tmp_path / "reports").iterdir()
        if not p.name.startswith("run_")
    }
    main(["ingest", "--config", str(cfg)])
    second = {
        p.name: p.read_bytes()
        for p in (tmp_path / "reports").iterdir()
        if not p.name.startswith("run_")
    }
    assert first == second
