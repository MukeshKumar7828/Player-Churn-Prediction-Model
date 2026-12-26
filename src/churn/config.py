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
    "models": {
        "logistic": {"c_values": [0.01, 0.1, 1.0, 10.0]},
        "boosting": {
            "search_size": 30,
            "learning_rate": [0.03, 0.05, 0.1],
            "max_leaf_nodes": [15, 31, 63],
            "min_samples_leaf": [20, 50, 100],
            "l2": [0.0, 1.0, 10.0],
            "max_iter": 300,
            "iter_step": 10,
        },
        "mlp": {
            "enabled": True,
            "hidden": [64, 32],
            "dropout": 0.2,
            "learning_rate": 0.001,
            "weight_decay": 0.0001,
            "batch_size": 512,
            "max_epochs": 100,
            "patience": 10,
        },
    },
    "eval": {
        "top_k": [0.1, 0.2],
        "calibration_bins": 10,
        "calibration_folds": 5,
        "min_segment_rows": 500,
        "min_group_players": 10,
        "max_skipped_share": 0.01,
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
class LogisticSettings:
    c_values: tuple[float, ...]


@dataclass(frozen=True)
class BoostingSettings:
    search_size: int
    learning_rate: tuple[float, ...]
    max_leaf_nodes: tuple[int, ...]
    min_samples_leaf: tuple[int, ...]
    l2: tuple[float, ...]
    max_iter: int
    iter_step: int


@dataclass(frozen=True)
class MlpSettings:
    enabled: bool
    hidden: tuple[int, ...]
    dropout: float
    learning_rate: float
    weight_decay: float
    batch_size: int
    max_epochs: int
    patience: int


@dataclass(frozen=True)
class Models:
    logistic: LogisticSettings
    boosting: BoostingSettings
    mlp: MlpSettings


@dataclass(frozen=True)
class Eval:
    top_k: tuple[float, ...]
    calibration_bins: int
    calibration_folds: int
    min_segment_rows: int
    min_group_players: int
    max_skipped_share: float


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
    models: Models
    eval: Eval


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


def _numbers(value: Any, key: str, minimum: float, strict: bool = False) -> tuple[float, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"config: {key} must be a non-empty list of numbers")
    out = tuple(_num(v, key) for v in value)
    if any(v < minimum or (strict and v == minimum) for v in out):
        bound = ">" if strict else ">="
        raise ConfigError(f"config: {key} values must be {bound} {minimum}")
    return out


def _ints(value: Any, key: str, minimum: int = 1) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"config: {key} must be a non-empty list of integers")
    return tuple(_int(v, key, minimum) for v in value)


def _models(cfg: dict[str, Any]) -> Models:
    logistic = LogisticSettings(
        c_values=_numbers(cfg["logistic"]["c_values"], "models.logistic.c_values", 0, True)
    )

    b, key = cfg["boosting"], "models.boosting"
    boosting = BoostingSettings(
        search_size=_int(b["search_size"], f"{key}.search_size"),
        learning_rate=_numbers(b["learning_rate"], f"{key}.learning_rate", 0, True),
        max_leaf_nodes=_ints(b["max_leaf_nodes"], f"{key}.max_leaf_nodes", 2),
        min_samples_leaf=_ints(b["min_samples_leaf"], f"{key}.min_samples_leaf"),
        l2=_numbers(b["l2"], f"{key}.l2", 0),
        max_iter=_int(b["max_iter"], f"{key}.max_iter"),
        iter_step=_int(b["iter_step"], f"{key}.iter_step"),
    )
    grid = (
        len(boosting.learning_rate)
        * len(boosting.max_leaf_nodes)
        * len(boosting.min_samples_leaf)
        * len(boosting.l2)
    )
    if boosting.search_size > grid:
        raise ConfigError(f"config: {key}.search_size is above the {grid} possible settings")
    if boosting.iter_step > boosting.max_iter:
        raise ConfigError(f"config: {key}.iter_step must not exceed max_iter")

    m, key = cfg["mlp"], "models.mlp"
    if not isinstance(m["enabled"], bool):
        raise ConfigError(f"config: {key}.enabled must be true or false")
    dropout = _num(m["dropout"], f"{key}.dropout")
    if not 0 <= dropout < 1:
        raise ConfigError(f"config: {key}.dropout must be in [0, 1)")
    rate = _num(m["learning_rate"], f"{key}.learning_rate")
    decay = _num(m["weight_decay"], f"{key}.weight_decay")
    if rate <= 0 or decay < 0:
        raise ConfigError(f"config: {key} learning_rate must be > 0 and weight_decay >= 0")
    mlp = MlpSettings(
        enabled=m["enabled"],
        hidden=_ints(m["hidden"], f"{key}.hidden"),
        dropout=dropout,
        learning_rate=rate,
        weight_decay=decay,
        batch_size=_int(m["batch_size"], f"{key}.batch_size"),
        max_epochs=_int(m["max_epochs"], f"{key}.max_epochs"),
        patience=_int(m["patience"], f"{key}.patience"),
    )
    return Models(logistic=logistic, boosting=boosting, mlp=mlp)


def _eval(cfg: dict[str, Any]) -> Eval:
    top_k = _numbers(cfg["top_k"], "eval.top_k", 0, True)
    if any(v > 1 for v in top_k):
        raise ConfigError("config: eval.top_k values must be in (0, 1]")
    return Eval(
        top_k=top_k,
        calibration_bins=_int(cfg["calibration_bins"], "eval.calibration_bins"),
        calibration_folds=_int(cfg["calibration_folds"], "eval.calibration_folds", 2),
        min_segment_rows=_int(cfg["min_segment_rows"], "eval.min_segment_rows"),
        min_group_players=_int(cfg["min_group_players"], "eval.min_group_players"),
        max_skipped_share=_unit_share(
            cfg["max_skipped_share"], "eval.max_skipped_share", allow_zero=True
        ),
    )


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
        models=_models(cfg["models"]),
        eval=_eval(cfg["eval"]),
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
