# Quickstart: Validate Labels and Features

Validation guide only; commands exist once the feature is implemented. Contracts:
[contracts/cli.md](contracts/cli.md), [contracts/feature-table.md](contracts/feature-table.md),
[contracts/leakage.md](contracts/leakage.md). Data details: [data-model.md](data-model.md).

## Prerequisites

- Feature 001 is done: `pip install -e ".[dev]"` has run (now includes scikit-learn).
- Simulated events ingested: `churn ingest` (default `config.yaml`, `simulate: true`).

## Scenario 1: Unit tests (hand-made logs)

```bash
pytest tests/test_windows.py tests/test_labels.py tests/test_features.py tests/test_config.py
```

Expected: pass. Boundary events at t - 29, t - 28, t, t + 13, t + 14 days and no event give the paper
labels (SC-001); every feature equals its hand-computed value for each case (SC-002).

## Scenario 2: Leakage checks

```bash
pytest tests/test_leakage.py
```

Expected: pass. Future-event mutation leaves features identical, the pre-cutoff mutation changes at
least one (SC-003), label isolation holds (SC-004), the mean ROC-AUC over 50 shuffles is consistent with 0.5 for 1-nearest-neighbour and logistic
regression (seeds 0 to 4) and not when validation answers are leaked,
and a deliberately leaky feature (the label copied into a column) is caught by the suspicious-feature
check (SC-005).

## Scenario 3: End to end on simulated data

```bash
churn ingest
churn build
```

Expected: exit 0, `SIMULATED` banner, table `features` and `reports/feature_report.json` with
`"data_origin": "simulated"`, 12 cutoffs, base rate near 0.30, and a runtime well under 5 minutes (SC-009).

## Scenario 4: Config-driven horizon

Set `windows.horizon_days: 7` in a copy of `config.yaml`, rerun `churn build --config <copy>`. Expected:
labels and the number of cutoffs change, no code edit (SC-006).

## Scenario 5: Determinism and keys

Run `churn build` twice and compare `reports/feature_report.json` and the `features` table. Expected:
identical (SC-008); (player, cutoff) unique and no non-finite value (SC-007).

## Scenario 6: Error paths

- No store (delete `data/work/events.duckdb`): exit 2 with `run 'churn ingest' first`.
- Data span too short for any cutoff: exit 2 naming the span and the minimum.
- A leaky feature above the AUC limit without an allow-list entry (test only): the check fails and
  names the feature; with an entry (feature, reason, date) it passes.
