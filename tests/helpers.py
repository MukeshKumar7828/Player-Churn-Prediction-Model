"""Hand-made event logs for tests."""

from datetime import datetime
from pathlib import Path

import duckdb
import yaml

CI_CONFIG = Path(__file__).parent / "ci_config.yaml"


def make_events_con(rows) -> duckdb.DuckDBPyConnection:
    """In-memory store with table `events`.

    Each row is (player_hash, event_time[, duration_s[, outcome]]).
    """
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE events (player_hash VARCHAR, event_time TIMESTAMP, event_type VARCHAR, "
        "duration_s BIGINT, duration_flag BOOLEAN, outcome VARCHAR)"
    )
    full = []
    for row in rows:
        player, when = row[0], row[1]
        duration = row[2] if len(row) > 2 else None
        outcome = row[3] if len(row) > 3 else None
        assert isinstance(when, datetime)
        full.append((player, when, "match", duration, False, outcome))
    if full:
        con.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", full)
    return con


def make_config(root: Path, **overrides) -> Path:
    """The CI config with every output redirected into `root`."""
    cfg = yaml.safe_load(CI_CONFIG.read_text(encoding="utf-8"))
    cfg["paths"] = {
        "work_dir": str(root / "work"),
        "reports_dir": str(root / "reports"),
        "data_record": "DATA.md",
        "simulated_dir": str(root / "simulated"),
    }
    cfg.update(overrides)
    path = root / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path
