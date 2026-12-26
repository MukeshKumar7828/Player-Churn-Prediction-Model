"""Run records: reports/run_<step>.json for every command (constitution Principle V).

Each record holds the effective config, the data hash, the git commit, the seeds, library versions
and the run time. Time and commit vary between runs, so determinism checks skip these files.
"""

from __future__ import annotations

import json
import platform
import subprocess
import time
from dataclasses import asdict
from importlib import metadata
from pathlib import Path
from typing import Any

from .config import Settings

PACKAGES = ("duckdb", "pandas", "numpy", "pyyaml", "scikit-learn", "scipy", "matplotlib", "torch")


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() or "unknown"


def _versions() -> dict[str, str]:
    versions = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def write_run_info(
    step: str,
    settings: Settings,
    config_path: str | Path,
    quality: dict[str, Any],
    started: float,
) -> Path:
    """Write reports/run_<step>.json; `started` is a time.perf_counter() value."""
    record = {
        "config": asdict(settings),
        "config_path": str(config_path),
        "data_hash": quality.get("data_hash"),
        "data_origin": quality.get("data_origin"),
        "git_commit": _git_commit(),
        "seeds": list(settings.seeds),
        "step": step,
        "versions": _versions(),
        "wall_clock_s": round(time.perf_counter() - started, 3),
    }
    out_dir = Path(settings.paths.reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"run_{step}.json"
    text = json.dumps(record, sort_keys=True, indent=2, default=str) + "\n"
    path.write_text(text, encoding="utf-8")
    return path
