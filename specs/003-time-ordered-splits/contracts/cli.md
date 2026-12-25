# Contract: Command line

## `churn split --config PATH`

Assigns feature rows to splits. `PATH` defaults to `config.yaml`.

| Behavior | Detail |
|----------|--------|
| Reads | Config; table `features`; `reports/feature_report.json` |
| Writes | Table `splits` (dropped and recreated); `reports/split_report.json`; `reports/run_split.json` (run record, data-model.md) |
| Console | Row counts in and out; per split: cutoff range, rows, players, churn rate; dropped cutoffs; held-out summary; checks; `SIMULATED` banner for simulated data |
| Idempotent | Same inputs and config give identical table and report |

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 2 | Input or config error: store or `features` missing or empty, feature report missing or stale, invalid split config, not enough cutoffs, any failed split check |

### Error messages

- No features: `error: features table is missing or empty: run 'churn build' first`
- Stale: `error: features were built with different windows: run 'churn build' again`
- Too few cutoffs: `error: not enough cutoffs for splits: <n> available, <m> needed`
- Failed check: `error: split check '<name>' failed: <detail>`

Nothing is written after exit 2.
