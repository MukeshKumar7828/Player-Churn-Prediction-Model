"""Store access and the end-to-end `churn build` command on simulated data."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
import yaml

from churn.cli import main
from churn.config import load_config
from churn.errors import InputError
from churn.features import build_feature_table, feature_columns
from churn.ingest import open_store, read_quality
from helpers import make_config, make_events_con


def read_table(config: Path) -> pd.DataFrame:
    con = open_store(load_config(config))
    try:
        return con.execute("SELECT * FROM features").df()
    finally:
        con.close()


# ---- store access ------------------------------------------------------------------------------


def test_open_store_missing_file(tmp_path):
    settings = load_config(make_config(tmp_path))
    with pytest.raises(InputError, match="run 'churn ingest' first"):
        open_store(settings)


def test_open_store_empty_events(tmp_path):
    settings = load_config(make_config(tmp_path))
    (tmp_path / "work").mkdir()
    con = duckdb.connect(str(tmp_path / "work" / "events.duckdb"))
    con.execute("CREATE TABLE events (player_hash VARCHAR, event_time TIMESTAMP)")
    con.close()
    with pytest.raises(InputError, match="events table is empty"):
        open_store(settings)


def test_open_store_without_events_table(tmp_path):
    settings = load_config(make_config(tmp_path))
    (tmp_path / "work").mkdir()
    duckdb.connect(str(tmp_path / "work" / "events.duckdb")).close()
    with pytest.raises(InputError, match="events table is empty"):
        open_store(settings)


def test_open_store_rejects_a_file_that_is_not_a_database(tmp_path):
    settings = load_config(make_config(tmp_path))
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "events.duckdb").write_text("not a database " * 100)
    with pytest.raises(InputError, match="cannot read"):
        open_store(settings)


def test_read_quality_missing(tmp_path):
    settings = load_config(make_config(tmp_path))
    with pytest.raises(InputError, match="quality_report.json"):
        read_quality(settings)


def test_read_quality_invalid_json(tmp_path):
    settings = load_config(make_config(tmp_path))
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "quality_report.json").write_text("{")
    with pytest.raises(InputError, match="quality_report.json"):
        read_quality(settings)


# ---- end to end --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("build")
    config = make_config(root)
    assert main(["ingest", "--config", str(config)]) == 0
    assert main(["build", "--config", str(config)]) == 0
    return root, config


def test_table_shape_and_keys(built):
    _, config = built
    settings = load_config(config)
    table = read_table(config)
    columns = feature_columns(settings, read_quality(settings))
    assert list(table.columns) == ["player_hash", "cutoff", "label", *columns]
    assert table["cutoff"].nunique() == 12
    assert not table.duplicated(["player_hash", "cutoff"]).any()
    values = table[list(columns)].to_numpy(dtype=float, na_value=np.nan)
    assert not np.isinf(values).any()
    nullable = {"mean_duration_28d", "win_rate_28d"}
    assert not table[[c for c in columns if c not in nullable]].isna().any().any()
    assert abs(table["label"].mean() - 0.30) < 0.03


def test_report_fields(built):
    root, config = built
    text = (root / "reports" / "feature_report.json").read_text(encoding="utf-8")
    report = json.loads(text)
    assert text.endswith("\n")
    assert list(report) == sorted(report)
    assert set(report) == {
        "activity_days",
        "base_rate",
        "checks",
        "cutoffs",
        "data_origin",
        "dropped_features",
        "feature_columns",
        "horizon_days",
        "rows_total",
    }
    assert report["data_origin"] == "simulated"
    assert report["rows_total"] == len(read_table(config))
    assert sum(c["rows"] for c in report["cutoffs"]) == report["rows_total"]
    assert report["checks"]["unique_key"]["status"] == "passed"
    assert report["checks"]["non_finite"]["status"] == "passed"
    assert report["checks"]["suspicious_feature"] == {
        "detail": "no validation partition",
        "status": "skipped",
    }


def test_build_is_deterministic(built, capsys):
    root, config = built
    report = root / "reports" / "feature_report.json"
    first_report, first_table = report.read_bytes(), read_table(config)
    assert main(["build", "--config", str(config)]) == 0
    assert report.read_bytes() == first_report
    pd.testing.assert_frame_equal(read_table(config), first_table)
    assert "SIMULATED" in capsys.readouterr().out


def test_horizon_change_needs_no_code_edit(built):
    root, _ = built
    report = root / "reports" / "feature_report.json"
    before = json.loads(report.read_text())
    config = make_config(root, windows={"horizon_days": 7})
    assert main(["build", "--config", str(config)]) == 0
    after = json.loads(report.read_text())
    assert after["horizon_days"] == 7
    assert len(after["cutoffs"]) == len(before["cutoffs"]) + 1
    assert after["base_rate"] != before["base_rate"]
    assert main(["build", "--config", str(make_config(root))]) == 0


def test_missing_store_exits_2(tmp_path, capsys):
    assert main(["build", "--config", str(make_config(tmp_path))]) == 2
    assert "run 'churn ingest' first" in capsys.readouterr().err


def test_short_span_exits_2(tmp_path, capsys):
    config = make_config(tmp_path)
    cfg = yaml.safe_load(config.read_text())
    cfg["simulator"]["days"] = 30
    config.write_text(yaml.safe_dump(cfg))
    main(["ingest", "--config", str(config)])
    capsys.readouterr()
    assert main(["build", "--config", str(config)]) == 2
    assert "data spans 30 days, needs at least 42" in capsys.readouterr().err


# ---- per-build checks inside build_feature_table -----------------------------------------------


def _tiny_log():
    start = datetime(2026, 1, 1, 12)
    return [
        (f"p{i:02d}", start + timedelta(days=d))
        for i in range(20)
        for d in range(0, 120 if i % 2 else 50, 3)
    ]


QUALITY = {
    "data_end": "2026-04-30",
    "optional_fields": {"duration_s": {"kept": False}, "outcome": {"kept": False}},
}


def _tiny(tmp_path):
    settings = load_config(make_config(tmp_path))
    con = make_events_con(_tiny_log())
    return con, settings, build_feature_table(con, settings, QUALITY)


def test_clean_validation_partition_passes(tmp_path):
    con, settings, table = _tiny(tmp_path)
    val = table.assign(**{c: 0 for c in feature_columns(settings, QUALITY)})
    checked = build_feature_table(con, settings, QUALITY, validation=val)
    pd.testing.assert_frame_equal(checked, table)


def test_suspicious_feature_stops_the_build(tmp_path):
    con, settings, table = _tiny(tmp_path)
    columns = feature_columns(settings, QUALITY)
    val = table.assign(**{c: 0 for c in columns}).assign(events_7d=table["label"])
    with pytest.raises(InputError, match=r"suspicious feature 'events_7d' \(AUC 1\.000\)"):
        build_feature_table(con, settings, QUALITY, validation=val)


def test_duplicate_keys_stop_the_build(tmp_path, monkeypatch):
    from churn import features

    real = features.all_label_rows
    monkeypatch.setattr(
        features, "all_label_rows", lambda *a: pd.concat([real(*a), real(*a).head(2)])
    )
    with pytest.raises(InputError, match="2 duplicate"):
        _tiny(tmp_path)


def test_non_finite_value_stops_the_build(tmp_path, monkeypatch):
    from churn import features

    real = features.compute_features

    def broken(*args):
        out = real(*args)
        out["events_7d"] = np.inf
        return out

    monkeypatch.setattr(features, "compute_features", broken)
    with pytest.raises(InputError, match="feature 'events_7d' has"):
        _tiny(tmp_path)


# ---- churn split end to end (feature 003) ------------------------------------------------------


def read_splits(config: Path) -> pd.DataFrame:
    con = open_store(load_config(config))
    try:
        return con.execute("SELECT * FROM splits").df()
    finally:
        con.close()


def test_split_end_to_end(built, capsys):
    root, config = built
    assert main(["split", "--config", str(config)]) == 0
    assert "SIMULATED" in capsys.readouterr().out
    splits = read_splits(config)
    assert list(splits.columns) == ["player_hash", "cutoff", "split"]
    assert not splits.duplicated(["player_hash", "cutoff"]).any()
    keys = list(zip(splits["cutoff"], splits["player_hash"], strict=True))
    assert keys == sorted(keys)
    held = set(splits.loc[splits["split"] == "heldout_test", "player_hash"])
    early = splits[splits["split"].isin(["train", "validation"])]
    assert held and not (set(early["player_hash"]) & held)
    report = json.loads((root / "reports" / "split_report.json").read_text(encoding="utf-8"))
    assert all(c["status"] == "passed" for c in report["checks"].values())
    assert abs(report["heldout"]["share_actual"] - 0.2) < 0.05  # 400 players; T023 checks 0.02
    assert report["splits"]["train"]["cutoffs"][-1] < report["splits"]["validation"]["cutoffs"][0]


def test_split_is_deterministic(built):
    root, config = built
    report = root / "reports" / "split_report.json"
    assert main(["split", "--config", str(config)]) == 0
    first_report, first_table = report.read_bytes(), read_splits(config)
    assert main(["split", "--config", str(config)]) == 0
    assert report.read_bytes() == first_report
    pd.testing.assert_frame_equal(read_splits(config), first_table)


def test_run_records_written(built):
    root, config = built
    assert main(["split", "--config", str(config)]) == 0
    for step in ("ingest", "build", "split"):
        record = json.loads((root / "reports" / f"run_{step}.json").read_text(encoding="utf-8"))
        assert record["step"] == step
        assert record["data_origin"] == "simulated"
        assert record["seeds"] == [0, 1, 2, 3, 4]


def test_split_on_stale_features_exits_2(built, capsys):
    root, config = built
    assert main(["build", "--config", str(make_config(root, windows={"horizon_days": 7}))]) == 0
    config = make_config(root)  # same file, back to the default horizon
    capsys.readouterr()
    assert main(["split", "--config", str(config)]) == 2
    assert "run 'churn build' again" in capsys.readouterr().err
    assert main(["build", "--config", str(config)]) == 0


def test_split_before_build_exits_2(tmp_path, capsys):
    config = make_config(tmp_path)
    assert main(["ingest", "--config", str(config)]) == 0
    capsys.readouterr()
    assert main(["split", "--config", str(config)]) == 2
    assert "run 'churn build' first" in capsys.readouterr().err
