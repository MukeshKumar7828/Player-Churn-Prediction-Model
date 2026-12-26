"""Train every model on the shared partitions and save its predictions.

Choices are made from train and validation only; test rows are scored but their labels are never
read. The manifest is written last and ties the predictions to the data, splits and settings.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

from .config import Settings
from .errors import InputError
from .log import log_rows
from .models import constant, gbm, logistic, mlp, rule
from .splits import SPLIT_NAMES, Partitions, load_partitions, read_feature_report

MODELS = {"constant": constant, "rule": rule, "logistic": logistic, "boosting": gbm, "mlp": mlp}
STALE_SPLITS = "splits were built from different features or settings: run 'churn split' again"


def model_names(settings: Settings) -> tuple[str, ...]:
    """The models this config trains, simplest first."""
    return tuple(n for n in MODELS if n != "mlp" or settings.models.mlp.enabled)


def predictions_dir(settings: Settings) -> Path:
    return Path(settings.paths.work_dir) / "predictions"


def _read_json(path: Path, hint: str) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError(hint) from None


def fingerprint(settings: Settings, quality: dict[str, Any]) -> str:
    """Hash of everything the predictions depend on."""
    reports = Path(settings.paths.reports_dir)
    content = {
        "data_hash": quality.get("data_hash"),
        "features": read_feature_report(settings, quality),
        "splits": _read_json(
            reports / "split_report.json", "splits are missing: run 'churn split' first"
        ),
        "seeds": list(settings.seeds),
        "models": asdict(settings.models),
        "calibration_folds": settings.eval.calibration_folds,
    }
    text = json.dumps(content, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def checked_partitions(
    con: duckdb.DuckDBPyConnection, settings: Settings, quality: dict[str, Any]
) -> Partitions:
    """`load_partitions`, refusing splits that no longer match the features or the config."""
    features_report = read_feature_report(settings, quality)
    path = Path(settings.paths.reports_dir) / "split_report.json"
    splits = _read_json(path, "splits are missing: run 'churn split' first")
    expected = {**asdict(settings.split), "seed": settings.seeds[0]}
    if splits["config"] != expected or splits["rows_in"] != features_report["rows_total"]:
        raise InputError(STALE_SPLITS)
    parts = load_partitions(con, settings)
    for name in SPLIT_NAMES:
        frame, recorded = getattr(parts, name), splits["splits"][name]
        rate = round(float(frame["label"].mean()), 6) if len(frame) else None
        if len(frame) != recorded["rows"] or rate != recorded["churn_rate"]:
            raise InputError(STALE_SPLITS)
    return parts


def train_models(
    parts: Partitions, settings: Settings
) -> tuple[dict[tuple[str, int], pd.DataFrame], dict[str, dict[str, Any]]]:
    """Fit every model for every seed; return predictions and what was chosen."""
    predictions, info = {}, {}
    val_base = float(parts.validation["label"].mean())
    for name in model_names(settings):
        info[name] = {}
        for seed in settings.seeds:
            fitted = MODELS[name].fit(parts.train, parts.validation, settings, seed)
            frames = []
            for split in SPLIT_NAMES:
                rows = getattr(parts, split)
                score = fitted.score(rows)
                frames.append(
                    rows[["player_hash", "cutoff"]].assign(
                        split=split,
                        label=rows["label"],
                        score=score,
                        probability=fitted.calibrator(score),
                    )
                )
            predictions[name, seed] = pd.concat(frames, ignore_index=True)
            y = parts.validation["label"]
            proba = fitted.predict_proba(parts.validation)
            ap = float(average_precision_score(y, fitted.score(parts.validation)))
            record = {
                **fitted.info,
                "validation_pr_auc": round(ap, 6),
                "validation_brier": round(float(brier_score_loss(y, proba)), 6),
            }
            if name != "constant":
                record["beats_constant"] = bool(ap > val_base)
            info[name][str(seed)] = record
    return predictions, info


def write_predictions(
    predictions: dict[tuple[str, int], pd.DataFrame], settings: Settings, mark: str
) -> Path:
    """Parquet per model and seed, then the manifest."""
    out = predictions_dir(settings)
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("*.parquet"), *out.glob("manifest.json")]:
        old.unlink()
    with duckdb.connect() as con:
        for (name, seed), frame in predictions.items():
            con.register("frame", frame)
            target = (out / f"{name}_{seed}.parquet").as_posix().replace("'", "''")
            con.execute(
                "COPY (SELECT player_hash, CAST(cutoff AS DATE) AS cutoff, split, label, score, "
                f"probability FROM frame) TO '{target}' (FORMAT parquet)"
            )
            con.unregister("frame")
    manifest = {
        "fingerprint": mark,
        "models": list(dict.fromkeys(name for name, _ in predictions)),
        "seeds": list(settings.seeds),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out


def run_training(
    con: duckdb.DuckDBPyConnection, settings: Settings, quality: dict[str, Any]
) -> dict[str, Any]:
    """Train, save predictions and write reports/train_report.json."""
    parts = checked_partitions(con, settings, quality)
    mark = fingerprint(settings, quality)
    predictions, info = train_models(parts, settings)
    rows = sum(len(getattr(parts, s)) for s in SPLIT_NAMES)
    log_rows("train.predict", rows, len(next(iter(predictions.values()))))
    write_predictions(predictions, settings, mark)
    report = {
        "data_origin": quality["data_origin"],
        "fingerprint": mark,
        "validation_base_rate": round(float(parts.validation["label"].mean()), 6),
        "models": info,
    }
    path = Path(settings.paths.reports_dir) / "train_report.json"
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report
