"""Strict YAML configuration loader: one file read by every step.

Unknown keys, wrong types and impossible values raise ConfigError before any data file is read.
Thresholds live only here, never in code, so they cannot be loosened after seeing data.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from .errors import ConfigError

EVENTS_TABLE = "events"

# Constitution Principle IV: splits are separated by at least 14 days, whatever the horizon.
MIN_GAP_DAYS = 14

DEFAULTS: dict[str, Any] = {
    "windows": {"activity_days": 28, "horizon_days": 14, "feature_days": [7, 14, 28]},
    "cutoffs": {"cadence_days": 7},
    "seeds": [0, 1, 2, 3, 4],
    "bootstrap": {"resamples": 1000},
    "leakage": {"suspicious_auc": 0.95, "shuffles": 50, "reviewed_features": []},
    "split": {"gap_days": 14, "val_cutoffs": 2, "test_cutoffs": 2, "heldout_player_share": 0.2},
    "gate": {
        "min_active_players": 5000,
        "min_cutoffs": 10,
        "churn_rate_range": [0.05, 0.80],
        "max_invalid_event_share": 0.05,
    },
    "simulate": False,
    "ingest": {
        "input_path": None,
        "format": "csv",
        "data_end_date": None,
        "naive_timezone": "UTC",
        "allowed_event_types": ["match", "session"],
        "max_duration_s": 86400,
        "optional_field_min_coverage": 0.95,
    },
    "simulator": {
        "players": 15000,
        "days": 120,
        "start_date": "2026-01-01",
        "target_churn_rate": 0.3,
    },
    "paths": {
        "work_dir": "data/work",
        "reports_dir": "reports",
        "data_record": "DATA.md",
        "simulated_dir": "data/simulated",
    },
}


@dataclass(frozen=True)
class Windows:
    activity_days: int
    horizon_days: int
    feature_days: tuple[int, ...]


@dataclass(frozen=True)
class Cutoffs:
    cadence_days: int


@dataclass(frozen=True)
class GateSettings:
    min_active_players: int
    min_cutoffs: int
    churn_rate_range: tuple[float, float]
    max_invalid_event_share: float


@dataclass(frozen=True)
class IngestSettings:
    input_path: str | None
    format: str
    data_end_date: date | None
    naive_timezone: str
    allowed_event_types: tuple[str, ...]
    max_duration_s: int
    optional_field_min_coverage: float


@dataclass(frozen=True)
class SimulatorSettings:
    players: int
    days: int
    start_date: date
    target_churn_rate: float


@dataclass(frozen=True)
class Paths:
    work_dir: str
    reports_dir: str
    data_record: str
    simulated_dir: str


@dataclass(frozen=True)
class Bootstrap:
    resamples: int


@dataclass(frozen=True)
class ReviewedFeature:
    feature: str
    reason: str
    reviewed: date


@dataclass(frozen=True)
class Leakage:
    suspicious_auc: float
    shuffles: int
    reviewed_features: tuple[ReviewedFeature, ...]


@dataclass(frozen=True)
class Split:
    gap_days: int
    val_cutoffs: int
    test_cutoffs: int
    heldout_player_share: float


@dataclass(frozen=True)
class Settings:
    windows: Windows
    cutoffs: Cutoffs
    seeds: tuple[int, ...]
    gate: GateSettings
    simulate: bool
    ingest: IngestSettings
    simulator: SimulatorSettings
    paths: Paths
    bootstrap: Bootstrap
    leakage: Leakage
    split: Split


def _merge(defaults: dict[str, Any], user: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for key, value in user.items():
        full = f"{prefix}{key}"
        if key not in defaults:
            raise ConfigError(f"config: unknown key '{full}'")
        if isinstance(defaults[key], dict):
            if not isinstance(value, dict):
                raise ConfigError(f"config: {full} must be a mapping")
            merged[key] = _merge(defaults[key], value, f"{full}.")
        else:
            merged[key] = value
    return merged


def _int(value: Any, key: str, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"config: {key} must be an integer >= {minimum}")
    return value


def _num(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"config: {key} must be a number")
    return float(value)


def _unit_share(value: Any, key: str, allow_zero: bool) -> float:
    number = _num(value, key)
    low_ok = number >= 0 if allow_zero else number > 0
    if not (low_ok and number <= 1):
        bound = "[0, 1]" if allow_zero else "(0, 1]"
        raise ConfigError(f"config: {key} must be in {bound}")
    return number


def _date(value: Any, key: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ConfigError(f"config: {key} must be an ISO date (YYYY-MM-DD)")


def _str_list(value: Any, key: str) -> tuple[str, ...]:
    ok = isinstance(value, list) and value and all(isinstance(v, str) and v for v in value)
    if not ok:
        raise ConfigError(f"config: {key} must be a non-empty list of strings")
    return tuple(value)


def _string(value: Any, key: str) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigError(f"config: {key} must be a non-empty string")
    return value


def _reviewed(value: Any) -> tuple[ReviewedFeature, ...]:
    key = "leakage.reviewed_features"
    if not isinstance(value, list):
        raise ConfigError(f"config: {key} must be a list")
    entries = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"feature", "reason", "reviewed"}:
            raise ConfigError(f"config: each {key} entry needs exactly feature, reason, reviewed")
        reason = item["reason"]
        entries.append(
            ReviewedFeature(
                feature=_string(item["feature"], f"{key}.feature"),
                reason=_string(
                    reason.strip() if isinstance(reason, str) else reason, f"{key}.reason"
                ),
                reviewed=_date(item["reviewed"], f"{key}.reviewed"),
            )
        )
    return tuple(entries)


def settings_from_dict(raw: dict[str, Any]) -> Settings:
    """Validate a raw mapping against the schema and return typed settings."""
    cfg = _merge(DEFAULTS, raw)

    simulate = cfg["simulate"]
    if not isinstance(simulate, bool):
        raise ConfigError("config: simulate must be true or false")

    w = cfg["windows"]
    feature_days = w["feature_days"]
    if not isinstance(feature_days, list) or not feature_days:
        raise ConfigError("config: windows.feature_days must be a non-empty list of integers")
    windows = Windows(
        activity_days=_int(w["activity_days"], "windows.activity_days"),
        horizon_days=_int(w["horizon_days"], "windows.horizon_days"),
        feature_days=tuple(_int(d, "windows.feature_days") for d in feature_days),
    )
    if windows.activity_days not in windows.feature_days:
        raise ConfigError("config: windows.feature_days must contain windows.activity_days")
    if min(windows.feature_days) >= windows.activity_days:
        raise ConfigError(
            "config: the smallest windows.feature_days must be below windows.activity_days"
        )
    cutoffs = Cutoffs(cadence_days=_int(cfg["cutoffs"]["cadence_days"], "cutoffs.cadence_days"))

    seeds = cfg["seeds"]
    if not isinstance(seeds, list) or not seeds:
        raise ConfigError("config: seeds must be a non-empty list of integers")
    seeds_t = tuple(_int(s, "seeds", minimum=0) for s in seeds)

    g = cfg["gate"]
    rng = g["churn_rate_range"]
    if not isinstance(rng, list) or len(rng) != 2:
        raise ConfigError("config: gate.churn_rate_range must be [min, max]")
    low = _unit_share(rng[0], "gate.churn_rate_range", allow_zero=True)
    high = _unit_share(rng[1], "gate.churn_rate_range", allow_zero=True)
    if low >= high:
        raise ConfigError("config: gate.churn_rate_range must have min < max")
    gate = GateSettings(
        min_active_players=_int(g["min_active_players"], "gate.min_active_players"),
        min_cutoffs=_int(g["min_cutoffs"], "gate.min_cutoffs"),
        churn_rate_range=(low, high),
        max_invalid_event_share=_unit_share(
            g["max_invalid_event_share"], "gate.max_invalid_event_share", allow_zero=False
        ),
    )

    i = cfg["ingest"]
    if i["format"] not in ("csv", "parquet"):
        raise ConfigError("config: ingest.format must be 'csv' or 'parquet'")
    tz = _string(i["naive_timezone"], "ingest.naive_timezone")
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ConfigError(
            f"config: ingest.naive_timezone '{tz}' is not a known time zone"
        ) from None
    end_date = (
        None if i["data_end_date"] is None else _date(i["data_end_date"], "ingest.data_end_date")
    )
    input_path = i["input_path"]
    if not simulate:
        if input_path is None:
            raise ConfigError("config: ingest.input_path is required when simulate is false")
        if end_date is None:
            raise ConfigError("config: ingest.data_end_date is required when simulate is false")
    if input_path is not None:
        input_path = _string(input_path, "ingest.input_path")
    ingest = IngestSettings(
        input_path=input_path,
        format=i["format"],
        data_end_date=end_date,
        naive_timezone=tz,
        allowed_event_types=_str_list(i["allowed_event_types"], "ingest.allowed_event_types"),
        max_duration_s=_int(i["max_duration_s"], "ingest.max_duration_s"),
        optional_field_min_coverage=_unit_share(
            i["optional_field_min_coverage"], "ingest.optional_field_min_coverage", allow_zero=True
        ),
    )

    s = cfg["simulator"]
    simulator = SimulatorSettings(
        players=_int(s["players"], "simulator.players"),
        days=_int(s["days"], "simulator.days"),
        start_date=_date(s["start_date"], "simulator.start_date"),
        target_churn_rate=_unit_share(
            s["target_churn_rate"], "simulator.target_churn_rate", allow_zero=False
        ),
    )
    if simulator.target_churn_rate >= 1:
        raise ConfigError("config: simulator.target_churn_rate must be below 1")

    bootstrap = Bootstrap(resamples=_int(cfg["bootstrap"]["resamples"], "bootstrap.resamples"))
    suspicious = _num(cfg["leakage"]["suspicious_auc"], "leakage.suspicious_auc")
    if not 0.5 < suspicious <= 1:
        raise ConfigError("config: leakage.suspicious_auc must be in (0.5, 1]")
    leakage = Leakage(
        suspicious_auc=suspicious,
        shuffles=_int(cfg["leakage"]["shuffles"], "leakage.shuffles", minimum=50),
        reviewed_features=_reviewed(cfg["leakage"]["reviewed_features"]),
    )

    sp = cfg["split"]
    min_gap = max(MIN_GAP_DAYS, windows.horizon_days)
    share = _num(sp["heldout_player_share"], "split.heldout_player_share")
    if not 0 < share <= 0.5:
        raise ConfigError(
            "config: split.heldout_player_share must be in (0, 0.5]; constitution Principle IV "
            "requires a held-out group"
        )
    split = Split(
        gap_days=_int(sp["gap_days"], "split.gap_days", minimum=min_gap),
        val_cutoffs=_int(sp["val_cutoffs"], "split.val_cutoffs", minimum=2),
        test_cutoffs=_int(sp["test_cutoffs"], "split.test_cutoffs", minimum=2),
        heldout_player_share=share,
    )

    p = cfg["paths"]
    paths = Paths(**{k: _string(p[k], f"paths.{k}") for k in p})

    return Settings(
        windows=windows,
        cutoffs=cutoffs,
        seeds=seeds_t,
        gate=gate,
        simulate=simulate,
        ingest=ingest,
        simulator=simulator,
        paths=paths,
        bootstrap=bootstrap,
        leakage=leakage,
        split=split,
    )


def load_config(path: str | Path) -> Settings:
    """Read and validate a YAML config file."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"config: cannot read {path}: {exc}") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"config: {path} is not valid YAML: {exc}") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError(f"config: {path} must contain a mapping at the top level")
    return settings_from_dict(raw)
