# Research: Data Gate and Ingest

All Technical Context items were resolvable from the TRD and PRD; no NEEDS CLARIFICATION remain.
Items below record the choices the spec left open.

## R1. Storage and SQL engine

- **Decision**: DuckDB, single file `data/work/events.duckdb`.
- **Rationale**: TRD key decision. Reads CSV and Parquet directly, scans without loading everything
  into memory, one file and no server.
- **Alternatives**: SQLite (slower analytics, TRD fallback only); plain pandas (memory risk at
  16 GB); Postgres (rejected in TRD).

## R2. Raw input formats and time zones

- **Decision**: Accept CSV and Parquet. Timestamps with an offset or `Z` are converted to UTC.
  Timestamps without an offset are interpreted in a configured zone (`ingest.naive_timezone`,
  default `UTC`) and the count of such rows is reported.
- **Rationale**: Sources vary; making the assumption explicit and counted satisfies "never silently
  repair".
- **Alternatives**: Reject naive timestamps (too strict for an unknown source); guess the zone (unsafe).

## R3. What counts as an invalid event (gate: under 5%)

- **Decision**: Invalid = rows dropped for missing player ID, unparseable or missing time, timestamp
  after `ingest.data_end_date`, or unknown event type, plus rows flagged for negative or implausibly
  long duration (`ingest.max_duration_s`). Exact duplicates are not invalid (removed and reported
  separately). Denominator: rows remaining after exact-duplicate removal. Out-of-order rows are
  sorted, not counted.
- **Rationale**: Spec FR-004/FR-005 and the TRD. Duplicates are a transport artifact; counting them
  would punish sources that retransmit. The definition is stated in the gate report.
- **Alternatives**: Count duplicates as invalid (conflates two defects); use rows_in as denominator
  (makes the share depend on duplicate rate).

## R4. Dropped versus flagged

- **Decision**: Missing ID, bad or future time, unknown event type: dropped, counted by reason. Bad
  duration: row kept, duration set to null, `duration_flag` recorded, counted. Balance:
  rows_in = kept + dropped (flagged rows are in kept; exact duplicates are in dropped).
- **Rationale**: An event with a bad duration still proves the player was active; dropping it would
  create false churn. TRD says durations are "flagged" and unknown types "counted, not silently kept".
- **Alternatives**: Drop all invalid rows (distorts activity and churn labels).

## R5. Data end date

- **Decision**: `ingest.data_end_date` is a required config key for real data (ISO date, the whole
  day included, UTC). For simulation it is derived from the simulator start date and length.
- **Rationale**: "After the data's end date" needs a fixed value known before analysis; inferring it
  from the data's own maximum would make the future-timestamp check vacuous.
- **Alternatives**: Use max observed time (cannot detect future rows); use run date (wrong for
  historic datasets).

## R6. Cutoff schedule and gate metrics

- **Decision**: Data start = earliest kept event date (UTC midnight). First cutoff = start + 28 days;
  cutoffs spaced `cutoffs.cadence_days` (7); last cutoff at most the day after the end date minus
  `windows.horizon_days`. For each cutoff t: active = players with an event in [t-28d, t); churned =
  active players with none in [t, t+14d). The "active per cutoff" check uses the minimum over
  cutoffs and names the worst one; churn rate = churned rows / active rows over all cutoffs.
- **Rationale**: Matches TRD Section 2 and the spec's "per cutoff" wording (a single weak cutoff
  fails). Computed in SQL with the cutoff filter in one function.
- **Alternatives**: Average active players per cutoff (hides weak weeks); per-cutoff churn range
  (spec asks for an overall rate).

## R7. Player ID anonymisation

- **Decision**: HMAC-SHA256 of the raw ID with a secret salt, hex-truncated to 32 characters. Salt
  from environment variable `CHURN_SALT` or a git-ignored `.salt` file; a missing salt on real data
  is an input error (exit 2). Hashing happens as rows are read; the raw column never reaches disk.
  Simulated data may use a fixed, documented demo salt, labeled as such.
- **Rationale**: TRD security section; keyed hashing resists dictionary attacks on guessable IDs.
- **Alternatives**: Unsalted SHA-256 (reversible by enumeration); random pseudonyms with a lookup
  table (stores raw IDs).

## R8. Licence check

- **Decision**: `DATA.md` has a "Licence record" section with four `Key: value` lines: Source, Terms
  link, Date read, Allowed use. The gate fails if the section is missing or any value is empty or an
  unfilled placeholder (`TBD`, `TODO`, `<...>`). Date read must be an ISO date.
- **Rationale**: TRD says the gate fails if the field is empty; a parseable format keeps the check
  testable. Judging whether the terms allow the use stays manual (spec assumption).
- **Alternatives**: Separate YAML file (TRD names DATA.md); free-form text search (untestable).
- **Simulated data**: there is no source or terms to record, so the check reports PASS with measured
  `n/a` and reason "not applicable: simulated data". Real data still fails on any empty field.

## R9. Simulator design

- **Decision**: NumPy generator seeded from `seeds[0]`. Each simulated player has a join day, a base
  weekly activity rate, and a daily hazard of leaving that depends on a hidden engagement level, so
  recent inactivity is genuinely predictive. Parameters (players, days, start date, target churn
  rate) live under `simulator.*` in config. Output: CSV in the raw format at
  `data/simulated/events.csv`, then ingested through the normal path; all reports carry
  `"data_origin": "simulated"` and the console prints a SIMULATED banner.
- **Rationale**: FR-014 asks for known structure, labeled; later modeling steps need a signal to
  find. Reusing ingest means the fallback path is tested by the same checks.
- **Alternatives**: Write straight into the store (skips validation); purely random events (no
  signal, uninformative for later steps).
- **Marking**: the raw CSV cannot carry a label column without changing the raw format, so the
  simulator also writes a sidecar `data/simulated/SIMULATED.txt` stating the data is synthetic.
- **Interpretation note**: SC-005 "zero raw IDs" is read as real player identifiers. Synthetic IDs
  in the simulated raw file are not personal data.

## R10. Exit codes and error mapping

- **Decision**: 0 success; 2 missing or unreadable file, schema mismatch, bad config, missing salt;
  3 gate failed and `simulate: false`. With `simulate: true` a failed gate is reported (FAIL lines
  and the "simulated" banner) and exit stays 0.
- **Rationale**: TRD Sections 3 and 8.

## R11. Configuration validation

- **Decision**: Strict loader: unknown keys, wrong types and impossible values (horizon <= 0,
  activity window <= 0, cadence <= 0, thresholds outside valid ranges, min churn >= max churn) raise
  a config error before any file is read. Threshold values live only in config; defaults are the
  TRD values.
- **Rationale**: Constitution Principles II and VI (pre-registered, not loosened in code).

## R12. Idempotence and determinism

- **Decision**: Rebuild the store tables from scratch each run, sort outputs by (player hash, event
  time, event type), write JSON with sorted keys and no run timestamps.
- **Rationale**: SC-004 requires byte-identical reports for identical inputs.
