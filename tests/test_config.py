"""Tests for the strict configuration loader (FR-015)."""

from pathlib import Path

import pytest
import yaml

from churn.config import load_config, settings_from_dict
from churn.errors import ConfigError

REAL = {"simulate": False, "ingest": {"input_path": "x.csv", "data_end_date": "2026-09-30"}}


def test_defaults_match_trd():
    s = settings_from_dict(REAL)
    assert s.windows.activity_days == 28
    assert s.windows.horizon_days == 14
    assert s.windows.feature_days == (7, 14, 28)
    assert s.cutoffs.cadence_days == 7
    assert s.seeds == (0, 1, 2, 3, 4)
    assert s.gate.min_active_players == 5000
    assert s.gate.min_cutoffs == 10
    assert s.gate.churn_rate_range == (0.05, 0.80)
    assert s.gate.max_invalid_event_share == 0.05
    assert s.ingest.max_duration_s == 86400
    assert s.ingest.optional_field_min_coverage == 0.95


def test_unknown_top_level_key_rejected():
    with pytest.raises(ConfigError, match="unknown key 'bogus'"):
        settings_from_dict({**REAL, "bogus": 1})


def test_unknown_nested_key_rejected():
    with pytest.raises(ConfigError, match="unknown key 'gate.bogus'"):
        settings_from_dict({**REAL, "gate": {"bogus": 1}})


@pytest.mark.parametrize(
    "override",
    [
        {"windows": {"horizon_days": 0}},
        {"windows": {"activity_days": -1}},
        {"cutoffs": {"cadence_days": 0}},
        {"windows": {"horizon_days": "14"}},
        {"windows": {"horizon_days": True}},
        {"gate": {"churn_rate_range": [0.8, 0.05]}},
        {"gate": {"churn_rate_range": [0.05, 0.05]}},
        {"gate": {"churn_rate_range": [-0.1, 0.5]}},
        {"gate": {"churn_rate_range": [0.1, 1.5]}},
        {"gate": {"max_invalid_event_share": 1.5}},
        {"gate": {"max_invalid_event_share": 0}},
        {"gate": {"min_active_players": 0}},
        {"gate": {"min_cutoffs": 0}},
        {"seeds": []},
        {"simulate": "yes"},
        {"ingest": {"format": "xlsx"}},
        {"ingest": {"naive_timezone": "Not/AZone"}},
        {"ingest": {"max_duration_s": 0}},
        {"ingest": {"optional_field_min_coverage": 1.5}},
        {"ingest": {"allowed_event_types": []}},
    ],
)
def test_impossible_values_rejected(override):
    cfg = {**REAL}
    for key, value in override.items():
        cfg[key] = {**cfg.get(key, {}), **value} if isinstance(value, dict) else value
    with pytest.raises(ConfigError, match="config:"):
        settings_from_dict(cfg)


def test_real_run_requires_data_end_date():
    with pytest.raises(ConfigError, match="data_end_date"):
        settings_from_dict({"simulate": False, "ingest": {"input_path": "x.csv"}})


def test_real_run_requires_input_path():
    with pytest.raises(ConfigError, match="input_path"):
        settings_from_dict({"simulate": False, "ingest": {"data_end_date": "2026-09-30"}})


def test_simulated_run_needs_no_end_date_or_input():
    s = settings_from_dict({"simulate": True})
    assert s.simulate is True
    assert s.ingest.data_end_date is None


def test_bad_date_rejected():
    with pytest.raises(ConfigError, match="data_end_date"):
        settings_from_dict(
            {"simulate": False, "ingest": {"input_path": "x", "data_end_date": "nope"}}
        )


def test_error_raised_before_any_file_is_read(tmp_path: Path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(yaml.safe_dump({"simulate": True, "bogus": 1}))
    with pytest.raises(ConfigError):
        load_config(cfg)


def test_missing_config_file_is_config_error(tmp_path: Path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "missing.yaml")


def test_shipped_config_yaml_is_valid():
    root = Path(__file__).resolve().parent.parent
    assert load_config(root / "config.yaml").simulate is True
    assert load_config(root / "tests" / "ci_config.yaml").simulate is True
