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


# ---- feature 002: bootstrap, leakage and feature windows ---------------------------------------

ENTRY = {"feature": "gap_max_28d", "reason": "checked by hand", "reviewed": "2026-11-30"}


def test_feature_002_defaults():
    s = settings_from_dict(REAL)
    assert s.bootstrap.resamples == 1000
    assert s.leakage.suspicious_auc == 0.95
    assert s.leakage.shuffles == 50
    assert s.leakage.reviewed_features == ()


def test_allow_list_entry_accepted():
    s = settings_from_dict({**REAL, "leakage": {"reviewed_features": [ENTRY]}})
    (entry,) = s.leakage.reviewed_features
    assert entry.feature == "gap_max_28d"
    assert entry.reason == "checked by hand"
    assert entry.reviewed.isoformat() == "2026-11-30"


@pytest.mark.parametrize(
    "entry",
    [
        {**ENTRY, "feature": ""},
        {**ENTRY, "reason": ""},
        {**ENTRY, "reason": "   "},
        {**ENTRY, "reviewed": "last week"},
        {**ENTRY, "extra": 1},
        {"feature": "x", "reason": "y"},
        "gap_max_28d",
    ],
)
def test_bad_allow_list_entry_rejected(entry):
    with pytest.raises(ConfigError, match="config:"):
        settings_from_dict({**REAL, "leakage": {"reviewed_features": [entry]}})


@pytest.mark.parametrize(
    "override",
    [
        {"leakage": {"reviewed_features": "gap_max_28d"}},
        {"leakage": {"suspicious_auc": 0.4}},
        {"leakage": {"suspicious_auc": 1.2}},
        {"leakage": {"bogus": 1}},
        {"leakage": {"shuffles": 49}},
        {"bootstrap": {"resamples": 0}},
        {"windows": {"feature_days": [7, 14]}},
        {"windows": {"feature_days": [28]}},
    ],
)
def test_feature_002_impossible_values_rejected(override):
    with pytest.raises(ConfigError, match="config:"):
        settings_from_dict({**REAL, **override})


# ---- split settings (feature 003) --------------------------------------------------------------


def test_split_defaults():
    s = settings_from_dict(REAL).split
    assert (s.gap_days, s.val_cutoffs, s.test_cutoffs) == (14, 2, 2)
    assert s.heldout_player_share == 0.2


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"split": {"gap_days": 7}}, "split.gap_days"),
        ({"split": {"gap_days": 10}, "windows": {"horizon_days": 7}}, "split.gap_days"),
        ({"split": {"gap_days": 20}, "windows": {"horizon_days": 21}}, "split.gap_days"),
        ({"split": {"val_cutoffs": 1}}, "split.val_cutoffs"),
        ({"split": {"test_cutoffs": 1}}, "split.test_cutoffs"),
        ({"split": {"heldout_player_share": 0}}, r"split.heldout_player_share .*\(0, 0.5\]"),
        ({"split": {"heldout_player_share": -0.1}}, "split.heldout_player_share"),
        ({"split": {"heldout_player_share": 0.6}}, "split.heldout_player_share"),
        ({"split": {"bogus": 1}}, "unknown key 'split.bogus'"),
    ],
)
def test_split_settings_rejected(override, message):
    with pytest.raises(ConfigError, match=message):
        settings_from_dict({**REAL, **override})


def test_split_upper_bounds_accepted():
    s = settings_from_dict({**REAL, "split": {"heldout_player_share": 0.5, "gap_days": 21}})
    assert s.split.heldout_player_share == 0.5
    wide = settings_from_dict({**REAL, "windows": {"horizon_days": 21}, "split": {"gap_days": 21}})
    assert wide.split.gap_days == 21


@pytest.mark.parametrize("path", ["config.yaml", "tests/ci_config.yaml"])
def test_shipped_configs_still_load(path):
    root = Path(__file__).resolve().parent.parent
    assert load_config(root / path).split.gap_days == 14


# ---- models and eval blocks (feature 004) -------------------------------------------------------


def test_models_and_eval_defaults():
    s = settings_from_dict(REAL)
    assert s.models.logistic.c_values == (0.01, 0.1, 1.0, 10.0)
    b = s.models.boosting
    assert (b.search_size, b.max_iter, b.iter_step) == (30, 300, 10)
    assert b.learning_rate == (0.03, 0.05, 0.1)
    assert b.max_leaf_nodes == (15, 31, 63)
    assert b.min_samples_leaf == (20, 50, 100)
    assert b.l2 == (0.0, 1.0, 10.0)
    m = s.models.mlp
    assert m.enabled is True
    assert (m.hidden, m.dropout, m.batch_size) == ((64, 32), 0.2, 512)
    assert (m.learning_rate, m.weight_decay, m.max_epochs, m.patience) == (0.001, 0.0001, 100, 10)
    e = s.eval
    assert e.top_k == (0.1, 0.2)
    assert (e.calibration_bins, e.calibration_folds) == (10, 5)
    assert (e.min_segment_rows, e.min_group_players, e.max_skipped_share) == (500, 10, 0.01)


@pytest.mark.parametrize(
    "override",
    [
        {"models": {"bogus": 1}},
        {"models": {"logistic": {"c_values": []}}},
        {"models": {"logistic": {"c_values": [0]}}},
        {"models": {"boosting": {"search_size": 0}}},
        {"models": {"boosting": {"search_size": 82}}},
        {"models": {"boosting": {"learning_rate": []}}},
        {"models": {"boosting": {"max_iter": 0}}},
        {"models": {"boosting": {"iter_step": 0}}},
        {"models": {"boosting": {"max_iter": 5, "iter_step": 10}}},
        {"models": {"mlp": {"enabled": "yes"}}},
        {"models": {"mlp": {"max_epochs": 0}}},
        {"models": {"mlp": {"patience": 0}}},
        {"models": {"mlp": {"batch_size": 0}}},
        {"models": {"mlp": {"dropout": 1.0}}},
        {"eval": {"top_k": []}},
        {"eval": {"top_k": [0]}},
        {"eval": {"calibration_bins": 0}},
        {"eval": {"calibration_folds": 1}},
        {"eval": {"max_skipped_share": 1.5}},
    ],
)
def test_impossible_model_and_eval_values_rejected(override):
    with pytest.raises(ConfigError, match="config:"):
        settings_from_dict({**REAL, **override})


def test_shipped_configs_load():
    root = Path(__file__).parent
    assert load_config(root.parent / "config.yaml").models.boosting.search_size == 30
    ci = load_config(root / "ci_config.yaml")
    assert ci.seeds == (0, 1) and ci.models.boosting.search_size == 3
