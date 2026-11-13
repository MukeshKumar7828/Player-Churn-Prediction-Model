# Contract: Reports

Both files are JSON, UTF-8, keys sorted, two-space indent, trailing newline, no run timestamps, so
identical inputs give byte-identical files. Field meanings are in [../data-model.md](../data-model.md).

## `reports/quality_report.json`

```json
{
  "balance_ok": true,
  "data_end": "2026-09-30",
  "data_hash": "9f2c...64 hex characters...",
  "data_origin": "real",
  "data_start": "2026-04-01",
  "dropped": {"bad_time": 0, "exact_duplicate": 12, "future_time": 3,
              "missing_player_id": 5, "unknown_event_type": 2},
  "flagged": {"duration_flag": 7, "naive_timezone_assumed": 0, "outcome_remapped": 0},
  "invalid_denominator": 100000,
  "invalid_events": 17,
  "invalid_share": 0.00017,
  "optional_fields": {"duration_s": {"coverage": 0.98, "kept": true},
                      "outcome": {"coverage": 0.40, "kept": false}},
  "rows_in": 100022,
  "rows_kept": 100000
}
```

Invariant: `rows_in == rows_kept + sum(dropped.values())` and `balance_ok` is true. If false, ingest
exits 2.

## `reports/gate_report.json`

```json
{
  "checks": [
    {"name": "active_players_per_cutoff", "measured": 4200, "limit": 5000,
     "status": "FAIL", "reason": "cutoff 2026-05-06 has 4200 active players, minimum 5000"},
    {"name": "weekly_cutoffs", "measured": 12, "limit": 10, "status": "PASS", "reason": ""},
    {"name": "churn_rate", "measured": 0.31, "limit": [0.05, 0.80], "status": "PASS", "reason": ""},
    {"name": "invalid_event_share", "measured": 0.00017, "limit": 0.05, "status": "PASS", "reason": ""},
    {"name": "licence_recorded", "measured": "complete", "limit": "complete",
     "status": "PASS", "reason": ""}
  ],
  "cutoffs": [{"cutoff": "2026-05-06", "active_players": 4200, "churned": 1300}],
  "data_origin": "real",
  "overall": "fail",
  "simulate_override": false
}
```

Rules: `checks` always lists all five in the order shown; `reason` is empty on PASS and names the
measured value, the limit and (for per-cutoff checks) the worst cutoff on FAIL; `overall` is `pass`
only if all checks PASS; when `data_origin` is `simulated` every console line and report carries the
word "simulated". For simulated data the `licence_recorded` check is PASS with `measured: "n/a"`
and reason `not applicable: simulated data`.
