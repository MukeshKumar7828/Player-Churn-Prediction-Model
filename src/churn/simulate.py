"""Simulator: seeded synthetic player events in the raw format, with known structure.

Used only when `simulate: true` (the data-gate fallback). Players join at random, have a hidden
engagement level, wind down their activity before leaving, and leave with a hazard calibrated so
the realised churn rate matches `simulator.target_churn_rate`. Everything is deterministic from
`seeds[0]`. Every output is labeled simulated.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .config import Settings

WIND_DOWN_DAYS = 10
WIND_DOWN_FACTOR = 0.3
SIMULATED_NOTE = (
    "This folder holds SIMULATED, synthetic player events produced by the churn simulator.\n"
    "No real players are represented. Every result derived from it must be labeled simulated.\n"
)


def _draws(settings: Settings) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(settings.seeds[0])
    n, d = settings.simulator.players, settings.simulator.days
    join = np.floor(d * 0.4 * rng.random(n)).astype(int)
    join[0] = 0
    engagement = rng.beta(2, 2, n)
    lifetime_u = rng.random(n)
    daily_u = rng.random((n, d))
    return join, engagement, lifetime_u, daily_u


def _activity(
    draws: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], scale: float, days: int
) -> np.ndarray:
    """Boolean matrix [player, day]: did the player have an event that day."""
    join, engagement, lifetime_u, daily_u = draws
    hazard = np.clip(scale * (1.2 - engagement) / 30.0, 1e-6, 0.99)
    life = np.floor(np.log(np.clip(lifetime_u, 1e-12, 1.0)) / np.log1p(-hazard)).astype(int) + 1
    leave = join + life
    day = np.arange(days)[None, :]
    alive = (day >= join[:, None]) & (day < leave[:, None])
    winding = alive & (day >= (leave - WIND_DOWN_DAYS)[:, None])
    p_event = (0.1 + 0.6 * engagement)[:, None] * np.where(winding, WIND_DOWN_FACTOR, 1.0)
    active = alive & (daily_u < p_event)
    active[0, 0] = True  # guarantees the data starts on day 0
    return active


def _churn_rate(active: np.ndarray, settings: Settings) -> float:
    """Realised churn rate over weekly cutoffs, matching the gate's definitions."""
    n, days = active.shape
    csum = np.concatenate([np.zeros((n, 1), dtype=int), np.cumsum(active, axis=1)], axis=1)
    window, horizon = settings.windows.activity_days, settings.windows.horizon_days
    total = churned = 0
    cutoff = window
    while cutoff + horizon <= days:
        is_active = (csum[:, cutoff] - csum[:, cutoff - window]) > 0
        has_future = (csum[:, cutoff + horizon] - csum[:, cutoff]) > 0
        total += int(is_active.sum())
        churned += int((is_active & ~has_future).sum())
        cutoff += settings.cutoffs.cadence_days
    return churned / total if total else 0.0


def _calibrated_activity(settings: Settings) -> np.ndarray:
    """Bisect the hazard scale so the realised churn rate matches the target."""
    draws = _draws(settings)
    days = settings.simulator.days
    target = settings.simulator.target_churn_rate
    low, high = np.log(0.01), np.log(50.0)
    best = _activity(draws, float(np.exp((low + high) / 2)), days)
    best_gap = float("inf")
    for _ in range(30):
        mid = (low + high) / 2
        active = _activity(draws, float(np.exp(mid)), days)
        rate = _churn_rate(active, settings)
        if abs(rate - target) < best_gap:
            best, best_gap = active, abs(rate - target)
        if rate < target:
            low = mid
        else:
            high = mid
    return best


def generate_events(settings: Settings) -> pd.DataFrame:
    """Synthetic events in the raw format (player_id, event_time, event_type, duration, outcome)."""
    active = _calibrated_activity(settings)
    player_idx, day_idx = np.nonzero(active)
    rng = np.random.default_rng([settings.seeds[0], 1])
    n = len(player_idx)
    seconds = rng.integers(0, 86400, n)
    start = pd.Timestamp(settings.simulator.start_date)
    times = start + pd.to_timedelta(day_idx, unit="D") + pd.to_timedelta(seconds, unit="s")
    return pd.DataFrame(
        {
            "player_id": [f"sim_{i:06d}" for i in player_idx],
            "event_time": times.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "event_type": rng.choice(["match", "session"], size=n, p=[0.7, 0.3]),
            "duration_s": rng.integers(60, 3600, n),
            "outcome": rng.choice(["win", "loss"], size=n),
        }
    )


def write_simulated_events(settings: Settings) -> tuple[Path, date]:
    """Write events.csv and a SIMULATED.txt note; return the CSV path and the inclusive end date."""
    out_dir = Path(settings.paths.simulated_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "events.csv"
    generate_events(settings).to_csv(path, index=False)
    (out_dir / "SIMULATED.txt").write_text(SIMULATED_NOTE, encoding="utf-8")
    end = settings.simulator.start_date + timedelta(days=settings.simulator.days - 1)
    return path, end
