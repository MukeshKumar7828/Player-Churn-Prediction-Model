# Data Model: Data Gate and Ingest

## Raw event (input, one row per match or session)

| Field | Type | Required | Rules |
|-------|------|----------|-------|
| player_id | string | yes | Missing or blank: row dropped, reason `missing_player_id`. |
| event_time | timestamp | yes | Unparseable or missing: dropped, `bad_time`. After `data_end_date`: dropped, `future_time`. Converted to UTC. |
| event_type | string | yes | Must be in `ingest.allowed_event_types` (default `match`, `session`); else dropped, `unknown_event_type`. |
| duration_s | integer | no | Negative or above `ingest.max_duration_s`: kept, value nulled, `duration_flag` set. |
| outcome | string | no | `win`, `loss`, `unknown`; other values mapped to `unknown` and counted. |

Only these five columns are read; any other column (for example names, emails or chat text) is
never loaded into the store. Optional columns are retained only if non-null in at least 95% of rows after cleaning
(`ingest.optional_field_min_coverage`); otherwise dropped and named in the quality report.

## Cleaned event (table `events` in the store)

| Field | Type | Notes |
|-------|------|-------|
| player_hash | string (32 hex) | HMAC-SHA256 of raw ID with salt; only identifier stored. |
| event_time | timestamp UTC | Sorted ascending within player. |
| event_type | string | Allowed values only. |
| duration_s | integer or null | Null when flagged or absent. |
| duration_flag | boolean | True when original value was negative or too long. |
| outcome | string or null | Present only if the column passed the coverage rule. |

Uniqueness: exact duplicate rows are removed, so (player_hash, event_time, event_type, duration_s,
outcome) is unique. Ordering is deterministic.

## Data-quality report (`reports/quality_report.json`)

| Field | Meaning |
|-------|---------|
| data_origin | `real` or `simulated` |
| rows_in | Rows read from raw input |
| rows_kept | Rows in the cleaned table |
| dropped | Object of counts by reason: `exact_duplicate`, `missing_player_id`, `bad_time`, `future_time`, `unknown_event_type` |
| flagged | Counts: `duration_flag`, `outcome_remapped`, `naive_timezone_assumed` |
| optional_fields | For `duration_s` and `outcome`: coverage and kept or dropped |
| invalid_events | Count used by the gate (dropped invalid reasons plus `duration_flag`) |
| invalid_denominator | Rows after exact-duplicate removal |
| invalid_share | invalid_events / invalid_denominator |
| balance_ok | True when rows_in = rows_kept + sum(dropped) |
| data_start, data_end | Earliest kept event date; configured end date |
| data_hash | SHA-256 (hex) of the cleaned events in table sort order; recorded later in `run.json` |

## Gate report (`reports/gate_report.json`)

| Field | Meaning |
|-------|---------|
| data_origin | `real` or `simulated` |
| overall | `pass` or `fail` |
| checks | List of five checks, each with `name`, `measured`, `limit`, `status` (`PASS`/`FAIL`), `reason` |
| cutoffs | List of cutoff dates with `active_players`, `churned`, used for the checks |
| simulate_override | True when a failure was tolerated because `simulate: true` |

Checks: `active_players_per_cutoff` (min over cutoffs, with worst cutoff date), `weekly_cutoffs`,
`churn_rate` (bounds inclusive), `invalid_event_share` (strictly below limit), `licence_recorded` (simulated data: PASS with measured `n/a` and reason
"not applicable: simulated data").

## Licence record (in `DATA.md`)

Four fields: Source, Terms link, Date read (ISO date), Allowed use. Complete only if all four are
non-empty and not placeholders. Plus free-text sampling method, bias, collection dates, and a
`Data origin: real | simulated` line.

## Configuration (`config.yaml`, keys used by this feature)

`windows.activity_days` (28), `windows.horizon_days` (14), `cutoffs.cadence_days` (7),
`seeds` ([0..4]), `gate.min_active_players` (5000), `gate.min_cutoffs` (10),
`gate.churn_rate_range` ([0.05, 0.80]), `gate.max_invalid_event_share` (0.05), `simulate` (false),
`ingest.input_path`, `ingest.format` (`csv`|`parquet`), `ingest.data_end_date` (required only when `simulate` is false),
`ingest.naive_timezone` (`UTC`), `ingest.allowed_event_types`, `ingest.max_duration_s` (86400),
`ingest.optional_field_min_coverage` (0.95), `simulator.players`, `simulator.days`,
`simulator.start_date`, `simulator.target_churn_rate`, `paths.work_dir`, `paths.reports_dir`,
`paths.data_record`. Unknown keys stop the run.

## State flow

raw file (or simulator output) → validated and anonymised `events` table + quality report →
gate computes cutoffs and counts from `events` → gate report → exit code.
