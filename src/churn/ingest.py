"""Ingest: read raw events, validate, normalise to UTC, anonymise, and write the events store.

Every dropped or flagged row is counted by reason and the counts must balance
(rows_in = rows_kept + dropped). Raw player IDs live only in memory and are replaced by a keyed
hash before anything is written. Names, emails and chat text are never read.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from .config import EVENTS_TABLE, Settings
from .errors import InputError
from .log import log_rows

RAW_COLUMNS = ("player_id", "event_time", "event_type", "duration_s", "outcome")
REQUIRED_COLUMNS = RAW_COLUMNS[:3]
DROP_REASONS = (
    "exact_duplicate",
    "missing_player_id",
    "bad_time",
    "future_time",
    "unknown_event_type",
)
OUTCOMES = ("win", "loss", "unknown")
DEMO_SALT = b"churn-simulated-demo-salt"
HASH_CHARS = 32

# A timestamp with a clock time followed by Z or a numeric offset.
_OFFSET = re.compile(r"[tT ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(?:[zZ]|[+-]\d{2}(?::?\d{2})?)$")


@dataclass(frozen=True)
class IngestResult:
    events: pd.DataFrame
    quality: dict[str, Any]


def load_salt(origin: str) -> bytes:
    """Salt from CHURN_SALT or a git-ignored .salt file; demo salt only for simulated data."""
    env = os.environ.get("CHURN_SALT", "").strip()
    if env:
        return env.encode("utf-8")
    salt_file = Path(".salt")
    if salt_file.is_file():
        value = salt_file.read_text(encoding="utf-8").strip()
        if value:
            return value.encode("utf-8")
    if origin == "simulated":
        return DEMO_SALT
    raise InputError("missing salt: set CHURN_SALT or create a git-ignored .salt file")


def hash_player_id(raw_id: str, salt: bytes) -> str:
    """Keyed hash of a raw player ID (HMAC-SHA256, truncated hex)."""
    return hmac.new(salt, raw_id.encode("utf-8"), hashlib.sha256).hexdigest()[:HASH_CHARS]


def read_raw(path: Path, fmt: str) -> pd.DataFrame:
    """Read only the five known columns, as text. Extra columns are never loaded."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"cannot read {path}: file not found")
    if path.stat().st_size == 0:
        raise InputError(f"cannot read {path}: file is empty")
    con = duckdb.connect(":memory:")
    try:
        try:
            rel = (
                con.read_csv(str(path), all_varchar=True)
                if fmt == "csv"
                else con.read_parquet(str(path))
            )
        except duckdb.Error as exc:
            raise InputError(f"cannot read {path}: {exc}") from exc
        columns = list(rel.columns)
        for name in REQUIRED_COLUMNS:
            if name not in columns:
                raise InputError(f"missing required column '{name}' in {path}")
        select = ", ".join(
            f'CAST("{c}" AS VARCHAR) AS {c}' if c in columns else f"CAST(NULL AS VARCHAR) AS {c}"
            for c in RAW_COLUMNS
        )
        con.register("raw_rel", rel)
        df = con.execute(f"SELECT {select} FROM raw_rel").df()
    except duckdb.Error as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    finally:
        con.close()
    if df.empty:
        raise InputError(f"cannot read {path}: file has no data rows")
    return df.astype(object).where(df.notna(), None)


def _parse_times(raw: pd.Series, naive_tz: str) -> tuple[pd.Series, pd.Series]:
    """UTC timestamps (NaT when unparseable) and a flag for naive timestamps assumed in naive_tz."""
    text = raw.fillna("").astype(str).str.strip()
    has_offset = text.str.contains(_OFFSET)
    parts = []
    if has_offset.any():
        parts.append(pd.to_datetime(text[has_offset], errors="coerce", utc=True, format="ISO8601"))
    if (~has_offset).any():
        naive = pd.to_datetime(text[~has_offset], errors="coerce", format="ISO8601")
        local = naive.dt.tz_localize(naive_tz, ambiguous="NaT", nonexistent="NaT")
        parts.append(local.dt.tz_convert("UTC"))
    ts = pd.concat(parts).reindex(text.index)
    return ts, (~has_offset) & ts.notna()


def _clean_text(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip()


def ingest_events(
    raw: pd.DataFrame, settings: Settings, data_end: date, origin: str, salt: bytes
) -> IngestResult:
    """Clean raw rows and build the quality report. Pure function of its inputs."""
    cfg = settings.ingest
    rows_in = len(raw)
    log_rows("ingest.read", rows_in, rows_in)

    dups = raw.duplicated(keep="first")
    dropped = dict.fromkeys(DROP_REASONS, 0)
    dropped["exact_duplicate"] = int(dups.sum())
    df = raw[~dups]
    denominator = len(df)
    log_rows("ingest.dedupe", rows_in, len(df))

    pid = _clean_text(df["player_id"])
    missing = pid == ""
    dropped["missing_player_id"] = int(missing.sum())
    df, pid = df[~missing], pid[~missing]

    ts, naive = _parse_times(df["event_time"], cfg.naive_timezone)
    bad = ts.isna()
    dropped["bad_time"] = int(bad.sum())
    df, pid, ts, naive = df[~bad], pid[~bad], ts[~bad], naive[~bad]

    end_exclusive = pd.Timestamp(data_end + timedelta(days=1), tz="UTC")
    future = ts >= end_exclusive
    dropped["future_time"] = int(future.sum())
    df, pid, ts, naive = df[~future], pid[~future], ts[~future], naive[~future]

    etype = _clean_text(df["event_type"]).str.lower()
    unknown = ~etype.isin([t.lower() for t in cfg.allowed_event_types])
    dropped["unknown_event_type"] = int(unknown.sum())
    df, pid, ts, naive, etype = (
        df[~unknown],
        pid[~unknown],
        ts[~unknown],
        naive[~unknown],
        etype[~unknown],
    )
    log_rows("ingest.validate", denominator, len(df))

    # duration: negative, non-numeric, non-integer or too long -> kept, value nulled, flagged
    raw_dur = _clean_text(df["duration_s"])
    dur_present = raw_dur != ""
    num = pd.to_numeric(raw_dur.where(dur_present), errors="coerce")
    valid_dur = num.notna() & (num == num.round()) & (num >= 0) & (num <= cfg.max_duration_s)
    dur_flag = dur_present & ~valid_dur
    duration = num.where(dur_present & valid_dur)
    n_kept = len(df)
    dur_cov = float(dur_present.mean()) if n_kept else 0.0
    keep_dur = dur_cov >= cfg.optional_field_min_coverage
    if not keep_dur:
        duration = pd.Series(float("nan"), index=duration.index)

    # outcome: unexpected values mapped to unknown and counted
    raw_out = _clean_text(df["outcome"]).str.lower()
    out_present = raw_out != ""
    remapped = out_present & ~raw_out.isin(OUTCOMES)
    outcome = raw_out.where(out_present & ~remapped, None).where(~remapped, "unknown")
    out_cov = float(out_present.mean()) if n_kept else 0.0
    keep_out = out_cov >= cfg.optional_field_min_coverage
    if not keep_out:
        outcome = pd.Series([None] * len(outcome), index=outcome.index, dtype=object)

    mapping = {u: hash_player_id(u, salt) for u in pid.unique()}
    events = pd.DataFrame(
        {
            "player_hash": pid.map(mapping).astype(object),
            "event_time": ts.dt.tz_convert("UTC").dt.tz_localize(None),
            "event_type": etype.astype(object),
            "duration_s": duration.astype("Int64"),
            "duration_flag": dur_flag.astype(bool),
            "outcome": outcome.astype(object).where(outcome.notna(), None),
        }
    )
    events = events.sort_values(
        ["player_hash", "event_time", "event_type", "duration_s", "outcome"],
        kind="stable",
        na_position="last",
    ).reset_index(drop=True)

    rows_kept = len(events)
    dropped_total = sum(dropped.values())
    balance_ok = rows_in == rows_kept + dropped_total
    if not balance_ok:
        raise InputError(
            f"row balance broken: rows_in={rows_in}, kept={rows_kept}, dropped={dropped_total}"
        )
    invalid_events = dropped_total - dropped["exact_duplicate"] + int(dur_flag.sum())
    share = invalid_events / denominator if denominator else 0.0
    quality = {
        "balance_ok": balance_ok,
        "data_end": data_end.isoformat(),
        "data_hash": data_hash(events),
        "data_origin": origin,
        "data_start": events["event_time"].min().date().isoformat() if rows_kept else None,
        "dropped": dropped,
        "flagged": {
            "duration_flag": int(dur_flag.sum()),
            "naive_timezone_assumed": int(naive.sum()),
            "outcome_remapped": int(remapped.sum()),
        },
        "invalid_denominator": denominator,
        "invalid_events": invalid_events,
        "invalid_share": round(share, 6),
        "optional_fields": {
            "duration_s": {"coverage": round(dur_cov, 6), "kept": keep_dur},
            "outcome": {"coverage": round(out_cov, 6), "kept": keep_out},
        },
        "rows_in": rows_in,
        "rows_kept": rows_kept,
    }
    log_rows("ingest.clean", rows_in, rows_kept)
    return IngestResult(events=events, quality=quality)


def data_hash(events: pd.DataFrame, chunk: int = 100_000) -> str:
    """SHA-256 over the cleaned events, one line per row, in table sort order."""
    digest = hashlib.sha256()
    for start in range(0, len(events), chunk):
        part = events.iloc[start : start + chunk]
        times = part["event_time"].dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        dur = part["duration_s"].astype("string").fillna("")
        flag = part["duration_flag"].map({True: "1", False: "0"})
        outc = part["outcome"].astype("string").fillna("")
        lines = (
            part["player_hash"].astype(str)
            + "|"
            + times
            + "|"
            + part["event_type"].astype(str)
            + "|"
            + dur
            + "|"
            + flag
            + "|"
            + outc
        )
        digest.update(("\n".join(lines) + "\n").encode("utf-8"))
    return digest.hexdigest()


def write_store(events: pd.DataFrame, path: Path) -> duckdb.DuckDBPyConnection:
    """Drop and recreate the events table in a DuckDB file; returns the open connection."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for stale in (path, path.with_name(path.name + ".wal")):
        stale.unlink(missing_ok=True)
    con = duckdb.connect(str(path))
    con.execute(
        f"CREATE TABLE {EVENTS_TABLE} (player_hash VARCHAR, event_time TIMESTAMP, "
        "event_type VARCHAR, duration_s BIGINT, duration_flag BOOLEAN, outcome VARCHAR)"
    )
    con.register("events_df", events)
    con.execute(
        f"INSERT INTO {EVENTS_TABLE} SELECT player_hash, CAST(event_time AS TIMESTAMP), "
        "event_type, duration_s, duration_flag, outcome FROM events_df"
    )
    con.unregister("events_df")
    log_rows("ingest.store", len(events), len(events))
    return con


def open_store(settings: Settings) -> duckdb.DuckDBPyConnection:
    """Open the events store written by ingest; stop when it is missing or has no events."""
    path = Path(settings.paths.work_dir) / "events.duckdb"
    if not path.is_file():
        raise InputError(f"cannot read {path}: run 'churn ingest' first")
    try:
        con = duckdb.connect(str(path))
    except duckdb.Error as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    try:
        rows = con.execute(f"SELECT count(*) FROM {EVENTS_TABLE}").fetchone()[0]
    except duckdb.CatalogException:
        rows = 0
    if not rows:
        con.close()
        raise InputError("events table is empty")
    return con


def read_quality(settings: Settings) -> dict[str, Any]:
    """The quality report written by ingest."""
    path = Path(settings.paths.reports_dir) / "quality_report.json"
    try:
        quality = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    missing = {"data_origin", "data_end", "optional_fields"} - set(quality)
    if missing:
        raise InputError(f"{path} lacks {', '.join(sorted(missing))}: run 'churn ingest' again")
    return quality


def write_quality_report(quality: dict[str, Any], reports_dir: str | Path) -> Path:
    """Write reports/quality_report.json: sorted keys, two-space indent, trailing newline."""
    out_dir = Path(reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "quality_report.json"
    path.write_text(json.dumps(quality, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path
