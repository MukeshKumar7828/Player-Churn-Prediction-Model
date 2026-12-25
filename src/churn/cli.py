"""Command-line entry point: `churn ingest`, `churn build` and `churn split`, with `--config PATH`.

Maps errors to exit codes (0 success, 2 input or schema error, 3 data gate failed).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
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
from .runinfo import write_run_info
from .splits import (
    SPLIT_NAMES,
    build_splits,
    read_feature_report,
    read_features,
    write_split_report,
    write_splits_table,
)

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
    split = sub.add_parser("split", help="assign feature rows to time-ordered splits")
    split.add_argument("--config", default="config.yaml", help="path to config.yaml")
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


def format_split(report: dict) -> str:
    """Console summary of a split assignment."""
    lines = []
    if report["data_origin"] == "simulated":
        lines.append("SIMULATED DATA: every result below is simulated.")
    lines.append(
        f"Splits (data origin: {report['data_origin']}, gap {report['config']['gap_days']}d)"
    )
    lines.append(f"  {'split':<14}{'cutoffs':<25}{'rows':>8}{'players':>9}{'churn':>9}")
    for name in SPLIT_NAMES:
        s = report["splits"][name]
        span = f"{s['cutoffs'][0]}..{s['cutoffs'][-1]}" if s["cutoffs"] else "-"
        rate = "n/a" if s["churn_rate"] is None else f"{s['churn_rate']:.3f}"
        lines.append(f"  {name:<14}{span:<25}{s['rows']:>8}{s['players']:>9}{rate:>9}")
    for d in report["dropped_cutoffs"]:
        lines.append(f"Dropped cutoff {d['cutoff']} (gap): {d['rows']} rows")
    h = report["heldout"]
    lines.append(
        f"Held-out players: {h['players']} (share {h['share_actual']:.3f}); "
        f"{h['rows_dropped']} of their train/validation rows dropped"
    )
    lines.append(f"Rows: {report['rows_in']} in, {report['rows_out']} out")
    lines += [f"Check {name}: {c['status']}" for name, c in report["checks"].items()]
    return "\n".join(lines)


def run_split(settings: Settings) -> int:
    """Assign feature rows to splits; write table `splits` and the split report."""
    con = open_store(settings)
    try:
        quality = read_quality(settings)
        feature_report = read_feature_report(settings, quality)
        features = read_features(con, feature_report)
        assignment, report = build_splits(features, settings, quality, feature_report)
        write_splits_table(con, assignment)
        write_split_report(report, settings)
    finally:
        con.close()
    print(format_split(report))
    return EXIT_OK


COMMANDS = {"ingest": run_ingest, "build": run_build, "split": run_split}


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    args = build_parser().parse_args(argv)
    try:
        settings = load_config(args.config)
        started = time.perf_counter()
        code = COMMANDS[args.command](settings)
        write_run_info(args.command, settings, args.config, read_quality(settings), started)
        return code
    except (ConfigError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
