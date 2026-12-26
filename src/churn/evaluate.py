"""Score saved predictions with a paired player bootstrap (research R5, R6).

Reads predictions only: nothing is trained or tuned here. Every model in a group is scored on the
same resamples, so differences between models are paired.
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from .checks import require_passed
from .config import Settings
from .errors import InputError
from .log import log_rows
from .metrics import Scored
from .splits import SPLITS_TABLE
from .train import fingerprint, model_names, predictions_dir

GROUPS = ("test", "heldout_test")
RESULT_COLUMNS = (
    "model", "group", "metric", "value", "ci_low", "ci_high",
    "seed_min", "seed_max", "base_rate", "rows", "players", "note",
)  # fmt: skip
COMPARISON_COLUMNS = (
    "group", "metric", "model_a", "model_b", "difference", "ci_low", "ci_high", "verdict",
)  # fmt: skip
LOWER_IS_BETTER = ("brier", "ece")
NO_DIFFERENCE = "no clear difference"
STALE = "predictions are stale or missing: run 'churn train' first"


def row_weights(player_index: np.ndarray, resamples: int, seed: int | list[int]) -> np.ndarray:
    """(resamples, rows) multiplicities from drawing players with replacement."""
    players = int(player_index.max()) + 1
    rng = np.random.default_rng(seed)
    counts = np.stack(
        [
            np.bincount(rng.integers(0, players, players), minlength=players)
            for _ in range(resamples)
        ]
    )
    return counts[:, player_index]


def verdict(metric: str, low: float | None, high: float | None) -> str:
    """Which model is better, only when the interval of a - b excludes zero."""
    if low is None or high is None or low <= 0 <= high:
        return NO_DIFFERENCE
    a_wins = (low > 0) != (metric in LOWER_IS_BETTER)
    return "a better" if a_wins else "b better"


def _interval(values: np.ndarray) -> tuple[float, float]:
    low, high = np.percentile(values, [2.5, 97.5])
    return round(float(low), 6), round(float(high), 6)


def evaluate_group(
    group: str, predictions: dict[tuple[str, int], pd.DataFrame], settings: Settings
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Result rows, pairwise comparisons and detail for one group of rows."""
    e = settings.eval
    seed = settings.seeds[0]
    frame = next(iter(predictions.values()))
    player_index, players = pd.factorize(frame["player_hash"])
    cutoff = pd.factorize(frame["cutoff"], sort=True)[0]
    key = np.random.default_rng([seed, 1]).permutation(len(frame))
    weights = row_weights(player_index, settings.bootstrap.resamples, seed)

    models: dict[str, list[Scored]] = {}
    for (name, _), part in predictions.items():
        scored = Scored(part["label"], part["score"], part["probability"], cutoff, key)
        models.setdefault(name, []).append(scored)

    points, boots, calibration, skipped = {}, {}, {}, 0
    for name, seeds in models.items():
        per_seed = [s.metrics(e.top_k, e.calibration_bins) for s in seeds]
        if any(p is None for p in per_seed):
            raise InputError(f"group '{group}' holds only one class")
        points[name] = per_seed
        metrics = list(per_seed[0])
        draws = np.full((len(seeds), len(weights), len(metrics)), np.nan)
        for i, scored in enumerate(seeds):
            for r, w in enumerate(weights):
                got = scored.metrics(e.top_k, e.calibration_bins, w)
                if got is not None:
                    draws[i, r] = [got[m] for m in metrics]
        valid = ~np.isnan(draws[0, :, 0])
        skipped = int((~valid).sum())
        boots[name] = draws[:, valid].mean(axis=0)
        calibration[name] = [
            {k: round(v, 6) for k, v in b.items()} for b in seeds[0].calibration(e.calibration_bins)
        ]

    notes = []
    if len(players) < e.min_group_players:
        notes.append(f"no interval: fewer than {e.min_group_players} players")
    elif skipped > e.max_skipped_share * len(weights):
        notes.append(f"no interval: {skipped} of {len(weights)} resamples held one class")
    has_interval = not notes
    if len(frame) < e.min_segment_rows:
        notes.append(f"segment under {e.min_segment_rows} rows")

    shared = {
        "base_rate": round(float(frame["label"].mean()), 6),
        "rows": len(frame),
        "players": len(players),
        "note": "; ".join(notes),
    }
    rows, comparisons = [], []
    metrics = list(next(iter(points.values()))[0])
    for name in models:
        for j, metric in enumerate(metrics):
            values = [p[metric] for p in points[name]]
            low, high = _interval(boots[name][:, j]) if has_interval else (None, None)
            rows.append(
                {
                    "model": name,
                    "group": group,
                    "metric": metric,
                    "value": round(float(np.mean(values)), 6),
                    "ci_low": low,
                    "ci_high": high,
                    "seed_min": round(min(values), 6),
                    "seed_max": round(max(values), 6),
                    **shared,
                }
            )
    for a, b in combinations([n for n in models if n != "constant"], 2):
        for j, metric in enumerate(metrics):
            gap = np.mean([p[metric] for p in points[a]]) - np.mean([p[metric] for p in points[b]])
            low, high = _interval(boots[a][:, j] - boots[b][:, j]) if has_interval else (None, None)
            comparisons.append(
                {
                    "group": group,
                    "metric": metric,
                    "model_a": a,
                    "model_b": b,
                    "difference": round(float(gap), 6),
                    "ci_low": low,
                    "ci_high": high,
                    "verdict": verdict(metric, low, high),
                }
            )
    return rows, comparisons, {"calibration": calibration, "skipped_resamples": skipped}


def load_predictions(
    con: duckdb.DuckDBPyConnection, settings: Settings, quality: dict[str, Any]
) -> dict[tuple[str, int], pd.DataFrame]:
    """Saved predictions, checked against the current settings and splits."""
    folder = predictions_dir(settings)
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError(STALE) from None
    if manifest["fingerprint"] != fingerprint(settings, quality):
        raise InputError(STALE)
    expected = con.execute(
        "SELECT player_hash, cutoff, split, label FROM features JOIN "
        f"{SPLITS_TABLE} USING (player_hash, cutoff) ORDER BY ALL"
    ).df()
    out = {}
    for name in model_names(settings):
        for seed in settings.seeds:
            path = folder / f"{name}_{seed}.parquet"
            if not path.is_file():
                raise InputError(STALE)
            frame = con.execute(
                "SELECT * FROM read_parquet(?) ORDER BY player_hash, cutoff, split",
                [path.as_posix()],
            ).df()
            same = len(frame) == len(expected) and all(
                (frame[c].to_numpy() == expected[c].to_numpy()).all()
                for c in ("player_hash", "cutoff", "split", "label")
            )
            if not same:
                raise InputError("predictions do not match the splits: run 'churn train' again")
            out[name, seed] = frame
    return out


def run_evaluation(
    con: duckdb.DuckDBPyConnection, settings: Settings, quality: dict[str, Any]
) -> tuple[dict[str, Any], dict[tuple[str, int], pd.DataFrame]]:
    """Write results.csv, comparisons.csv and evaluation.json."""
    require_passed(settings, quality)
    predictions = load_predictions(con, settings, quality)
    rows, comparisons, detail = [], [], {}
    for group in GROUPS:
        part = {k: f[f["split"] == group].reset_index(drop=True) for k, f in predictions.items()}
        size = len(next(iter(part.values())))
        log_rows(f"evaluate.{group}", size, size)
        group_rows, group_comparisons, detail[group] = evaluate_group(group, part, settings)
        rows += group_rows
        comparisons += group_comparisons

    reports = Path(settings.paths.reports_dir)
    train_report = json.loads((reports / "train_report.json").read_text(encoding="utf-8"))
    warnings = [
        f"{name} (seed {seed}) does not beat a constant prediction on validation"
        for name, seeds in train_report["models"].items()
        for seed, record in seeds.items()
        if not record.get("beats_constant", True)
    ]
    results = pd.DataFrame(rows, columns=list(RESULT_COLUMNS))
    results = results.sort_values(["group", "model", "metric"], kind="stable")
    _write_csv(results, reports / "results.csv")
    _write_csv(
        pd.DataFrame(comparisons, columns=list(COMPARISON_COLUMNS)), reports / "comparisons.csv"
    )
    summary = {
        "data_origin": quality["data_origin"],
        "network": "included" if settings.models.mlp.enabled else "not built",
        "resamples": settings.bootstrap.resamples,
        "calibration_seed": settings.seeds[0],
        "notes": [
            "Intervals cover sampling of players, not differences between time periods.",
            "These are predictions of who stops playing; they say nothing about why.",
        ],
        "warnings": warnings,
        "groups": detail,
    }
    path = reports / "evaluation.json"
    path.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return {**summary, "results": rows}, predictions


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, float_format="%.6f", lineterminator="\n")
