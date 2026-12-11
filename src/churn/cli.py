"""Command-line entry point: `churn ingest` and `churn build`, each with `--config PATH`.

Maps errors to exit codes (0 success, 2 input or schema error, 3 data gate failed).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from .config import Settings, load_config
from .errors import ConfigError, InputError
from .features import build_feature_table, write_feature_report, write_features_table
from .gate import (
    GateResult,
    evaluate_gate,
    failure_lines,
    format_gate,
    write_gate_report,
)
from .ingest import (
    ingest_events,
    load_salt,
    open_store,
    read_quality,
    read_raw,
    write_quality_report,
    write_store,
)
from .log import log_rows  # noqa: F401  (re-exported for callers)

log = logging.getLogger("churn")

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_GATE_FAILED = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="churn", description="Player churn pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="ingest raw events, then run the data gate")
    ingest.add_argument("--config", default="config.yaml", help="path to config.yaml")
    build = sub.add_parser("build", help="build the labelled feature table from ingested events")
    build.add_argument("--config", default="config.yaml", help="path to config.yaml")
    return parser


def decide_exit(result: GateResult, simulate: bool) -> int:
    """0 when the gate passes or simulation is on; 3 when it fails on real data."""
    if result.passed or simulate:
        return EXIT_OK
    return EXIT_GATE_FAILED


def _resolve_source(settings: Settings) -> tuple[Path, str, str, date]:
    """Raw file path, its format, the data origin and the inclusive data end date."""
    if settings.simulate:
        from .simulate import write_simulated_events

        path, data_end = write_simulated_events(settings)
        return path, "csv", "simulated", data_end
    return (
        Path(settings.ingest.input_path),
        settings.ingest.format,
        "real",
        settings.ingest.data_end_date,
    )


def run_ingest(settings: Settings) -> int:
    """Run ingest, then the gate, and return the exit code."""
    input_path, fmt, origin, data_end = _resolve_source(settings)
    salt = load_salt(origin)
    raw = read_raw(input_path, fmt)
    result = ingest_events(raw, settings, data_end, origin, salt)
    con = write_store(result.events, Path(settings.paths.work_dir) / "events.duckdb")
    try:
        write_quality_report(result.quality, settings.paths.reports_dir)
        gate_result = evaluate_gate(con, result.quality, settings)
        write_gate_report(gate_result, settings.paths.reports_dir)
    finally:
        con.close()
    print(format_gate(gate_result))
    for line in failure_lines(gate_result):
        print(line, file=sys.stderr)
    return decide_exit(gate_result, settings.simulate)


def format_build(report: dict) -> str:
    """Console summary of a feature build."""
    lines = []
    if report["data_origin"] == "simulated":
        lines.append("SIMULATED DATA: every result below is simulated.")
    lines.append(f"Feature table (data origin: {report['data_origin']})")
    lines.append(f"  {'cutoff':<12}{'rows':>8}{'churned':>9}")
    lines += [f"  {c['cutoff']:<12}{c['rows']:>8}{c['churned']:>9}" for c in report["cutoffs"]]
    base = report["base_rate"]
    lines.append(f"Rows: {report['rows_total']}  base rate: {'n/a' if base is None else base}")
    lines.append(f"Features: {len(report['feature_columns'])}")
    lines += [f"  dropped {d['feature']}: {d['reason']}" for d in report["dropped_features"]]
    for name, check in report["checks"].items():
        detail = f" ({check['detail']})" if check["detail"] else ""
        lines.append(f"Check {name}: {check['status']}{detail}")
    return "\n".join(lines)


def run_build(settings: Settings) -> int:
    """Build the feature table and its report from the ingested events."""
    con = open_store(settings)
    try:
        quality = read_quality(settings)
        table = build_feature_table(con, settings, quality)
        write_features_table(con, table)
        _, report = write_feature_report(con, table, settings, quality)
    finally:
        con.close()
    print(format_build(report))
    return EXIT_OK


COMMANDS = {"ingest": run_ingest, "build": run_build}


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    args = build_parser().parse_args(argv)
    try:
        settings = load_config(args.config)
        return COMMANDS[args.command](settings)
    except (ConfigError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
