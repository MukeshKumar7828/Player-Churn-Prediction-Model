# Contract: Command line

## `churn ingest --config PATH`

Runs ingest, then the data gate. `PATH` defaults to `config.yaml`.

| Behavior | Detail |
|----------|--------|
| Reads | Config file, raw events (or simulator output when `simulate: true`), `DATA.md`, salt from `CHURN_SALT` or `.salt` |
| Writes | `data/work/events.duckdb`, `reports/quality_report.json`, `reports/gate_report.json` |
| Console | Row counts in and out per step; a gate table with one line per check: name, measured, limit, PASS/FAIL, reason; overall result; `SIMULATED` banner when applicable |
| Idempotent | Same inputs and config overwrite outputs with identical content |

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success, or gate failed but `simulate: true` |
| 2 | Input or schema error: raw file missing or unreadable, required column missing or wrong type, invalid config or unknown key, missing salt on real data |
| 3 | Data gate failed and `simulate: false`; failing thresholds listed on stderr |

### Error messages

- Missing file: `error: cannot read <path>: <cause>`
- Schema mismatch: `error: missing required column '<name>' in <path>`
- Config: `error: config: unknown key '<key>'` or `error: config: <key> must be <rule>`
- Gate: `gate failed: <check name> measured <value>, limit <limit>` (one line per failed check)

Nothing downstream runs after exit 2 or 3.
