# Quickstart: Validate Data Gate and Ingest

Validation guide only; commands exist once the feature is implemented. Contracts:
[contracts/cli.md](contracts/cli.md), [contracts/inputs.md](contracts/inputs.md),
[contracts/reports.md](contracts/reports.md).

## Prerequisites

- Python 3.11, then `pip install -e .[dev]` from the repo root.
- `CHURN_SALT` set (any non-empty secret) or a git-ignored `.salt` file, for real data.
- `DATA.md` with a complete licence record (real-data scenarios only).

## Scenario 1: Unit and fixture tests (no real data)

```bash
pytest tests/test_config.py tests/test_ingest.py tests/test_gate.py tests/test_simulate.py
```

Expected: all pass. Crafted defect files confirm quality-report counts match seeded defects exactly
(SC-001), each threshold passes and fails correctly (SC-002), and the row balance holds (SC-007).

## Scenario 2: Simulated end-to-end (fallback path)

Set `simulate: true` in a copy of `config.yaml`, then:

```bash
churn ingest --config tests/ci_config.yaml
echo $?
```

Expected: exit 0, a `SIMULATED` banner, `reports/quality_report.json` and `reports/gate_report.json`
both with `"data_origin": "simulated"`, finished in under 5 minutes (SC-006).

## Scenario 3: Determinism

Run Scenario 2 twice and compare the reports byte for byte:

```bash
churn ingest --config tests/ci_config.yaml && cp -r reports /tmp/r1
churn ingest --config tests/ci_config.yaml && diff -r reports /tmp/r1
```

Expected: no differences (SC-004).

## Scenario 4: Real sample gate

Point `ingest.input_path` at a raw sample, set `ingest.data_end_date`, fill the licence record, and
run `churn ingest`. Expected: a PASS/FAIL line for each of five thresholds; exit 0 on pass, 3 on any
fail. Use `reports/gate_report.json` to record the real-data-or-simulator decision by 2026-11-22
(SC-003).

## Scenario 5: Error paths

- Missing input file: exit 2 naming the path.
- Raw file missing the `event_time` column: exit 2 naming the column.
- Empty licence field: gate FAIL on `licence_recorded`, exit 3.
- Unknown config key: exit 2 before any file is read.

## Scenario 6: Privacy check

Search all written files for a known raw test ID; expected: no matches (SC-005, real-data scenarios).
