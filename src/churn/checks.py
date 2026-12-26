"""Leakage checks on the project's own training and validation rows (constitution Principle I).

The test and held-out rows are never read here. Evaluation refuses to run unless this report
passed and matches the current data, features and splits.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

from .config import Settings
from .errors import InputError
from .leakage import check_shuffled_labels, check_suspicious_features
from .splits import read_feature_report
from .train import checked_partitions

REPORT = "leakage_report.json"


def _fingerprint(settings: Settings, quality: dict[str, Any]) -> str:
    reports = Path(settings.paths.reports_dir)
    try:
        splits = json.loads((reports / "split_report.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError("splits are missing: run 'churn split' first") from None
    content = {
        "data_hash": quality.get("data_hash"),
        "features": read_feature_report(settings, quality),
        "splits": splits,
        "leakage": asdict(settings.leakage),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def _highest_auc(rows: pd.DataFrame, columns: tuple[str, ...]) -> tuple[str, float]:
    scores = {}
    for name in columns:
        auc = roc_auc_score(rows["label"], rows[name])
        scores[name] = float(max(auc, 1 - auc))
    best = max(scores, key=scores.get)
    return best, round(scores[best], 6)


def run_checks(
    con: duckdb.DuckDBPyConnection, settings: Settings, quality: dict[str, Any]
) -> dict[str, Any]:
    """Run both checks, write the report, and raise InputError naming any that failed."""
    parts = checked_partitions(con, settings, quality)
    columns = list(parts.columns)

    def fit_score(rows: pd.DataFrame, labels: np.ndarray, val: pd.DataFrame) -> np.ndarray:
        model = HistGradientBoostingClassifier(early_stopping=False, random_state=0)
        return model.fit(rows[columns], labels).predict_proba(val[columns])[:, 1]

    single = check_suspicious_features(parts.validation, parts.columns, settings)
    shuffled = check_shuffled_labels(
        parts.train,
        parts.validation,
        fit_score,
        settings.seeds[0],
        settings.leakage.shuffles,
    )
    feature, auc = _highest_auc(parts.validation, parts.columns)
    checks = {
        r.name: {"status": "passed" if r.passed else "failed", "detail": r.detail}
        for r in (shuffled, single)
    }
    checks[single.name] |= {"highest_auc": auc, "feature": feature}
    report = {
        "checks": checks,
        "data_origin": quality["data_origin"],
        "fingerprint": _fingerprint(settings, quality),
    }
    path = Path(settings.paths.reports_dir) / REPORT
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    failed = [f"{n}: {c['detail']}" for n, c in checks.items() if c["status"] != "passed"]
    if failed:
        raise InputError("leakage check failed: " + "; ".join(failed))
    return report


def require_passed(settings: Settings, quality: dict[str, Any]) -> None:
    """Stop unless the current data and splits have a passing leakage report."""
    hint = "no passing, current leakage report: run 'churn check' first"
    try:
        text = (Path(settings.paths.reports_dir) / REPORT).read_text(encoding="utf-8")
        report = json.loads(text)
    except (OSError, json.JSONDecodeError):
        raise InputError(hint) from None
    passed = all(c["status"] == "passed" for c in report["checks"].values())
    if not passed or report["fingerprint"] != _fingerprint(settings, quality):
        raise InputError(hint)
