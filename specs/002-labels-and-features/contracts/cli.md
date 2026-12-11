# Contract: Command line

## `churn build --config PATH`

Builds the feature table from the events store written by `churn ingest`. `PATH` defaults to
`config.yaml`.

| Behavior | Detail |
|----------|--------|
| Reads | Config; `data/work/events.duckdb` table `events`; `reports/quality_report.json` |
| Writes | Table `features` in the same DuckDB file (dropped and recreated each run); `reports/feature_report.json` |
| Console | Row counts in and out per step; a table of cutoffs with rows and churn counts; the base rate; checks run; `SIMULATED` banner for simulated data |
| Idempotent | Same inputs and config give identical table and report |

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 2 | Input or config error: store or `events` table missing or empty, quality report missing, invalid or unknown config key, no valid cutoffs, duplicate (player, cutoff) keys, non-finite feature values, suspicious feature without an allow-list entry |

### Error messages

- Store missing: `error: cannot read <path>: run 'churn ingest' first`
- Empty events: `error: events table is empty`
- No cutoffs: `error: no valid cutoffs: data spans <n> days, needs at least <activity+horizon>`
- Non-finite: `error: feature '<name>' has <n> non-finite values`
- Duplicate keys: `error: <n> duplicate (player, cutoff) keys`
- Suspicious: `error: suspicious feature '<name>' (AUC <x>) is not in leakage.reviewed_features`

Nothing downstream runs after exit 2.
