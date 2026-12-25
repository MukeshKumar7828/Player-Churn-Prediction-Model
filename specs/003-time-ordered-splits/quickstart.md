# Quickstart: Validate Time-Ordered Splits

Contracts: [contracts/cli.md](contracts/cli.md), [contracts/splits.md](contracts/splits.md). Data
details: [data-model.md](data-model.md).

## Prerequisites

- Features 001 and 002 done; `churn ingest` and `churn build` have run on the default config.

## Scenario 1: Unit tests

```bash
pytest tests/test_splits.py tests/test_config.py
```

Expected: pass. The 12-cutoff paper table gives 6 train, 2 validation, 2 test and drops cutoffs 7
and 10 (SC-001); a cutoff exactly 14 days after a split is kept; each broken assignment fails its
named check (SC-004).

## Scenario 2: End to end on simulated data

```bash
churn split
```

Expected: exit 0, `SIMULATED` banner, `reports/split_report.json` with four splits, held-out share
within 0.02 of 0.20 (SC-003), every check `passed`, runtime under 1 minute (SC-008).

## Scenario 3: Isolation

Query `splits` for held-out players in `train` or `validation`: 0 rows. Count (player, cutoff)
duplicates: 0 (SC-002).

## Scenario 4: Config-driven

Set `split.val_cutoffs: 3` in a copy of `config.yaml` and rerun `churn split --config <copy>`:
train loses one cutoff, no code edit (SC-005).

## Scenario 5: Determinism and model inputs

Run `churn split` twice and compare the report and table: identical (SC-006). In Python,
`load_partitions` returns frames with no missing values and imputation medians equal to the training
medians (SC-007).

## Scenario 6: Error paths

- Run `churn split` before `churn build` on a fresh work folder: exit 2, "run 'churn build' first".
- Change `windows.horizon_days` without rebuilding: exit 2, "run 'churn build' again".
- `split.gap_days: 7` with horizon 14: config error before any work.
