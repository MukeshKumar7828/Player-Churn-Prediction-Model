"""Data gate: pass or fail on the pre-registered thresholds before any modeling starts.

Counts active and churned players per weekly cutoff from the cleaned events (the only place the
cutoff window filter is written), evaluates five checks, and writes the gate report. Thresholds
come from config and are never loosened here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import duckdb

from .config import EVENTS_TABLE, Settings

CHECK_NAMES = (
    "active_players_per_cutoff",
    "weekly_cutoffs",
    "churn_rate",
    "invalid_event_share",
    "licence_recorded",
)
LICENCE_KEYS = ("Source", "Terms link", "Date read", "Allowed use")
NOT_APPLICABLE_SIMULATED = "not applicable: simulated data"


@dataclass(frozen=True)
class CutoffCount:
    cutoff: date
    active_players: int
    churned: int


@dataclass(frozen=True)
class LicenceResult:
    ok: bool
    reason: str


@dataclass(frozen=True)
class GateResult:
    report: dict[str, Any]
    passed: bool


def cutoff_schedule(
    data_start: date, data_end: date, activity_days: int, horizon_days: int, cadence_days: int
) -> list[date]:
    """Weekly cutoffs: first one activity window after the data start, last one with a full horizon.

    data_end is inclusive, so the data ends at the following midnight.
    """
    first = data_start + timedelta(days=activity_days)
    last = data_end + timedelta(days=1) - timedelta(days=horizon_days)
    cutoffs: list[date] = []
    t = first
    while t <= last:
        cutoffs.append(t)
        t += timedelta(days=cadence_days)
    return cutoffs


def count_active_and_churned(
    con: duckdb.DuckDBPyConnection, cutoff: date, activity_days: int, horizon_days: int
) -> tuple[int, int]:
    """Active players at the cutoff and how many of them churn.

    Active: an event in [t - activity_days, t). Churned: no event in [t, t + horizon_days).
    This is the single place the window filters are written.
    """
    t = datetime.combine(cutoff, time.min)
    window_start = t - timedelta(days=activity_days)
    window_end = t + timedelta(days=horizon_days)
    sql = f"""
        WITH active AS (
            SELECT DISTINCT player_hash FROM {EVENTS_TABLE}
            WHERE event_time >= ? AND event_time < ?
        ), future AS (
            SELECT DISTINCT player_hash FROM {EVENTS_TABLE}
            WHERE event_time >= ? AND event_time < ?
        )
        SELECT count(*),
               count(*) FILTER (WHERE player_hash NOT IN (SELECT player_hash FROM future))
        FROM active
    """
    row = con.execute(sql, [window_start, t, t, window_end]).fetchone()
    return int(row[0]), int(row[1])


def compute_cutoff_counts(
    con: duckdb.DuckDBPyConnection, data_end: date, settings: Settings
) -> list[CutoffCount]:
    start = con.execute(f"SELECT min(event_time) FROM {EVENTS_TABLE}").fetchone()[0]
    if start is None:
        return []
    cutoffs = cutoff_schedule(
        start.date(),
        data_end,
        settings.windows.activity_days,
        settings.windows.horizon_days,
        settings.cutoffs.cadence_days,
    )
    return [
        CutoffCount(
            t,
            *count_active_and_churned(
                con, t, settings.windows.activity_days, settings.windows.horizon_days
            ),
        )
        for t in cutoffs
    ]


def _is_placeholder(value: str) -> bool:
    v = value.strip()
    return not v or v.upper() in {"TBD", "TODO"} or (v.startswith("<") and v.endswith(">"))


def check_licence(path: Path) -> LicenceResult:
    """The licence record in DATA.md must have Source, Terms link, Date read, Allowed use filled."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        return LicenceResult(False, f"cannot read {path}: {exc}")
    section: list[str] | None = None
    for line in text.splitlines():
        if re.match(r"^##\s+Licence record\s*$", line, re.IGNORECASE):
            section = []
        elif line.startswith("## "):
            if section is not None:
                break
        elif section is not None:
            section.append(line)
    if section is None:
        return LicenceResult(False, "DATA.md has no 'Licence record' section")
    values: dict[str, str] = {}
    for line in section:
        match = re.match(r"^\s*(?:[-*]\s*)?([A-Za-z ]+?)\s*:\s*(.*)$", line)
        if match:
            values[match.group(1).strip().lower()] = match.group(2).strip()
    for key in LICENCE_KEYS:
        if _is_placeholder(values.get(key.lower(), "")):
            return LicenceResult(
                False, f"licence record incomplete: {key} is empty or a placeholder"
            )
    try:
        date.fromisoformat(values["date read"])
    except ValueError:
        return LicenceResult(False, "licence record incomplete: Date read must be YYYY-MM-DD")
    return LicenceResult(True, "")


def _check(name: str, measured: Any, limit: Any, ok: bool, reason: str) -> dict[str, Any]:
    return {
        "name": name,
        "measured": measured,
        "limit": limit,
        "status": "PASS" if ok else "FAIL",
        "reason": "" if ok else reason,
    }


def build_checks(
    counts: list[CutoffCount],
    invalid_share: float,
    licence: LicenceResult,
    settings: Settings,
    licence_not_applicable: bool = False,
) -> list[dict[str, Any]]:
    """The five checks, always in CHECK_NAMES order."""
    g = settings.gate

    if counts:
        worst = min(counts, key=lambda c: (c.active_players, c.cutoff))
        active_ok = worst.active_players >= g.min_active_players
        active_measured: int = worst.active_players
        active_reason = (
            f"cutoff {worst.cutoff} has {worst.active_players} active players, "
            f"minimum {g.min_active_players}"
        )
    else:
        active_ok, active_measured, active_reason = False, 0, "no cutoffs available"

    total_active = sum(c.active_players for c in counts)
    if total_active:
        rate: float | None = round(sum(c.churned for c in counts) / total_active, 6)
        lo, hi = g.churn_rate_range
        churn_ok = lo <= sum(c.churned for c in counts) / total_active <= hi
        churn_reason = f"churn rate {rate} outside [{lo}, {hi}]"
    else:
        rate, churn_ok, churn_reason = None, False, "no active players, churn rate undefined"

    if licence_not_applicable:
        licence_check = _check("licence_recorded", "n/a", "complete", True, "")
        licence_check["reason"] = NOT_APPLICABLE_SIMULATED
    else:
        licence_check = _check(
            "licence_recorded",
            "complete" if licence.ok else "incomplete",
            "complete",
            licence.ok,
            licence.reason,
        )

    return [
        _check(
            "active_players_per_cutoff",
            active_measured,
            g.min_active_players,
            active_ok,
            active_reason,
        ),
        _check(
            "weekly_cutoffs",
            len(counts),
            g.min_cutoffs,
            len(counts) >= g.min_cutoffs,
            f"{len(counts)} weekly cutoffs available, minimum {g.min_cutoffs}",
        ),
        _check("churn_rate", rate, list(g.churn_rate_range), churn_ok, churn_reason),
        _check(
            "invalid_event_share",
            round(invalid_share, 6),
            g.max_invalid_event_share,
            invalid_share < g.max_invalid_event_share,
            f"invalid-event share {round(invalid_share, 6)} is not below "
            f"{g.max_invalid_event_share}",
        ),
        licence_check,
    ]


def evaluate_gate(
    con: duckdb.DuckDBPyConnection, quality: dict[str, Any], settings: Settings
) -> GateResult:
    """Run the five checks against the cleaned events and the quality report."""
    origin = quality["data_origin"]
    counts = compute_cutoff_counts(con, date.fromisoformat(quality["data_end"]), settings)
    simulated = origin == "simulated"
    licence = (
        LicenceResult(True, NOT_APPLICABLE_SIMULATED)
        if simulated
        else check_licence(Path(settings.paths.data_record))
    )
    checks = build_checks(
        counts, float(quality["invalid_share"]), licence, settings, licence_not_applicable=simulated
    )
    passed = all(c["status"] == "PASS" for c in checks)
    report = {
        "checks": checks,
        "cutoffs": [
            {
                "cutoff": c.cutoff.isoformat(),
                "active_players": c.active_players,
                "churned": c.churned,
            }
            for c in counts
        ],
        "data_origin": origin,
        "overall": "pass" if passed else "fail",
        "simulate_override": (not passed) and settings.simulate,
    }
    return GateResult(report=report, passed=passed)


def write_gate_report(result: GateResult, reports_dir: str | Path) -> Path:
    """Write reports/gate_report.json: sorted keys, two-space indent, trailing newline."""
    out_dir = Path(reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "gate_report.json"
    path.write_text(json.dumps(result.report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def _fmt(value: Any) -> str:
    return json.dumps(value) if isinstance(value, list) else str(value)


def format_gate(result: GateResult) -> str:
    """Console table: one line per check, then the overall result."""
    rep = result.report
    lines = []
    if rep["data_origin"] == "simulated":
        lines.append("SIMULATED DATA: every result below is simulated.")
    lines.append(f"Data gate (data origin: {rep['data_origin']})")
    for c in rep["checks"]:
        line = (
            f"  {c['status']:<4}  {c['name']:<27} measured={_fmt(c['measured'])} "
            f"limit={_fmt(c['limit'])}"
        )
        if c["reason"]:
            line += f"  -- {c['reason']}"
        lines.append(line)
    lines.append(f"Overall: {rep['overall'].upper()}")
    if rep["simulate_override"]:
        lines.append("Gate failed but simulate is true: continuing (simulated run).")
    return "\n".join(lines)


def failure_lines(result: GateResult) -> list[str]:
    """One `gate failed: ...` line per failing check, for stderr."""
    return [
        f"gate failed: {c['name']} measured {_fmt(c['measured'])}, limit {_fmt(c['limit'])}"
        for c in result.report["checks"]
        if c["status"] == "FAIL"
    ]
