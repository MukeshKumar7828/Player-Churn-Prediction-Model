---

description: "Task list for Data Gate and Ingest"
---

# Tasks: Data Gate and Ingest

**Input**: Design documents from `/specs/001-data-gate-ingest/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. The constitution (Principle VII) and TRD require tests written from the
definitions before the code they verify; write each test task first and confirm it fails.

**Organization**: Grouped by user story. US1 (gate) works on a store and a quality-report dict that
tests build directly, so it does not depend on ingest; US2 (ingest) produces those inputs for real;
US3 (simulator) reuses both.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: US1, US2 or US3 (user story phases only)
- Paths are relative to `C:\Users\Mukes\projects\player-churn\`

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [X] T001 Create directories `src/churn/`, `tests/fixtures/`, `data/`, `reports/` per plan.md, with `src/churn/__init__.py`
- [X] T002 Create `pyproject.toml`: Python 3.11, package `churn` (src layout), console script `churn = churn.cli:main`, runtime deps duckdb, pandas, numpy, pyyaml; dev deps pytest, pytest-cov, ruff; ruff and pytest settings
- [X] T003 [P] Create `.gitignore` ignoring `data/` (except `data/README.md`), `.env`, `.salt`, `reports/` scratch outputs, `__pycache__/`, `.venv/`
- [X] T004 [P] Create `data/README.md` (what goes in `data/`, never commit raw data, cite the source) and `reports/.gitkeep`
- [X] T005 [P] Create `DATA.md` template with the "Licence record" section (Source, Terms link, Date read, Allowed use left blank), plus sampling method, bias, collection dates and `Data origin: real | simulated` lines, per contracts/inputs.md
- [X] T006 Run `git init` in the repo root, then generate the dependency lock file from `pyproject.toml` with `uv lock` and commit it (closes the constitution TODO on pinned versions)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Config, errors and CLI plumbing that every story needs

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T007 Implement `src/churn/errors.py`: `ConfigError` and `InputError`, each with `exit_code = 2` (exit 3 is produced by `decide_exit` in T019, so there is no gate exception class)
- [X] T008 [P] Write failing `tests/test_config.py`: unknown key rejected; wrong types rejected; impossible values rejected (horizon <= 0, activity window <= 0, cadence <= 0, `gate.churn_rate_range` min >= max or outside 0..1, `gate.max_invalid_event_share` outside 0..1); defaults match TRD values (28, 14, 7, 5000, 10, [0.05, 0.80], 0.05); real-data run without `ingest.data_end_date` rejected; error raised before any file is read
- [X] T009 Implement `src/churn/config.py`: strict YAML loader into typed settings for keys in data-model.md (windows, cutoffs, seeds, gate.*, simulate, ingest.*, simulator.*, paths.*); define the `events` table name constant; require `ingest.data_end_date` only when `simulate` is false; raise `ConfigError` with messages from contracts/cli.md (depends on T007, T008)
- [X] T010 [P] Create `config.yaml` with TRD defaults, `ingest.max_duration_s: 86400`, `simulate: true`, and a commented real-data block (`ingest.input_path`, `ingest.format`, `ingest.data_end_date`) to uncomment when `simulate` is set to false; create `tests/ci_config.yaml` (simulate: true, small simulator size, temp output paths) (depends on T009)
- [X] T011 Implement `src/churn/cli.py` skeleton: argparse `churn ingest --config PATH` (default `config.yaml`), mapping `ConfigError`/`InputError` to exit 2 with `error: ...` on stderr, and a row-count logging helper (`step, rows_in, rows_out`) used by every step (depends on T007, T009)

**Checkpoint**: Config validates strictly and the CLI maps errors to exit codes

---

## Phase 3: User Story 1 - Check a real data sample against the gate (Priority: P1) 🎯 MVP

**Goal**: Given a cleaned `events` table and a quality report, produce a PASS/FAIL result for the five
thresholds with measured value, limit and reason, write `reports/gate_report.json`, and decide the exit code.

**Independent Test**: Run the gate on hand-built event tables where each threshold's value is known;
each threshold passes and fails correctly and the licence check responds to DATA.md variants.

### Tests for User Story 1 ⚠️ write first, confirm they fail

- [X] T012 [P] [US1] Write failing `tests/test_gate.py`: cutoff schedule (first = start + 28 days, weekly, last at most end date + 1 day minus 14 days); active-player and churn counts on a tiny hand-built table including boundary events at t, t - 28d, t - 29d, t + 13d, t + 14d; each of the five checks passes and fails (active players per cutoff uses the minimum and names the worst cutoff; exactly 10 cutoffs passes, 9 fails; churn rate exactly 0.05 and 0.80 pass, just outside fails; invalid share exactly 0.05 fails because the limit is "under"); all five checks always listed in order; licence variants (including simulated data: PASS with measured `n/a`); `decide_exit` returns 0 on pass, 3 on fail with simulate false, 0 on fail with simulate true and `simulate_override` true; report JSON has sorted keys and is byte-identical across two runs
- [X] T013 [P] [US1] Create licence fixtures in `tests/fixtures/`: `data_complete.md`, `data_empty_field.md`, `data_placeholder.md` (TBD, TODO, `<...>`), `data_missing_section.md`, `data_bad_date.md`

### Implementation for User Story 1

- [X] T014 [US1] Implement cutoff schedule function in `src/churn/gate.py` per research.md R6 (data start = earliest event date at UTC midnight; spacing from `cutoffs.cadence_days`; windows from config)
- [X] T015 [US1] Implement active-player and churn counting in `src/churn/gate.py` as DuckDB SQL over the `events` table, with the `[t - activity_days, t)` and `[t, t + horizon_days)` filters written once in one function (Principle I); returns per-cutoff `active_players` and `churned` (depends on T014)
- [X] T016 [US1] Implement licence check in `src/churn/gate.py`: parse the "Licence record" section of `DATA.md`; fail if the section is missing, any of Source, Terms link, Date read, Allowed use is empty or a placeholder (`TBD`, `TODO`, `<...>`), or Date read is not an ISO date (research.md R8) (depends on T013)
- [X] T017 [US1] Implement `evaluate_gate` in `src/churn/gate.py`: the five checks in contracts/reports.md order with `name`, `measured`, `limit`, `status`, `reason` (reason names measured value, limit and worst cutoff on FAIL); invalid-share check strictly below the limit; churn bounds inclusive; write `reports/gate_report.json` with sorted keys, two-space indent, trailing newline, fields `cutoffs`, `data_origin`, `overall`, `simulate_override` (depends on T014, T015, T016)
- [X] T018 [US1] Implement console output in `src/churn/gate.py`: one line per check (name, measured, limit, PASS/FAIL, reason), overall result, and `gate failed: <check> measured <value>, limit <limit>` lines on stderr for each failure (depends on T017)
- [X] T019 [US1] Implement `decide_exit(result, simulate)` in `src/churn/cli.py`: 0 on pass, 3 on fail when `simulate` is false, 0 on fail when true (sets `simulate_override`) (depends on T011, T017)

**Checkpoint**: US1 verified by `pytest tests/test_gate.py tests/test_config.py`; the gate is usable on any prepared table

---

## Phase 4: User Story 2 - Ingest and validate raw events with a quality report (Priority: P1)

**Goal**: Load raw CSV or Parquet events into the anonymised, UTC-normalised `events` table and write
a quality report whose counts balance; wire ingest and the gate together in `churn ingest`.

**Independent Test**: Ingest a file seeded with known defects; the quality report counts equal the
seeded defects exactly, the balance holds, and no raw ID appears in any written file.

### Tests for User Story 2 ⚠️ write first, confirm they fail

- [X] T020 [P] [US2] Create `tests/fixtures/defects.csv` (mixed time zones, exact duplicates, missing IDs, future timestamp, unparseable time, unknown event type, negative and too-long duration, out-of-order rows, outcome values outside win/loss/unknown, naive timestamps) with expected counts in `tests/fixtures/defects_expected.json`
- [X] T021 [P] [US2] Write failing `tests/test_ingest.py`: UTC normalisation (same instants); duplicates removed and counted; drops by reason (`missing_player_id`, `bad_time`, `future_time`, `unknown_event_type`); flags (`duration_flag`, `outcome_remapped`, `naive_timezone_assumed`); out-of-order rows sorted but not counted; `rows_in == rows_kept + sum(dropped)` and `balance_ok`; invalid share uses the rows-after-dedup denominator; optional column kept at 95% coverage and dropped below it, named in the report; Parquet and CSV give equal results; no raw ID bytes in the DuckDB file, reports or logs; missing file, empty file, missing required column and missing salt raise `InputError` (exit 2); two runs give byte-identical report and identical table; quality report JSON sorted keys; a file with extra `email` and `chat` columns loads with those columns absent from the `events` table, the DuckDB file and the reports (FR-017); `data_hash` is identical across two runs on the same input and changes when any kept event changes

### Implementation for User Story 2

- [X] T022 [US2] Implement raw reading in `src/churn/ingest.py`: CSV and Parquet via DuckDB per `ingest.format`, selecting only the five known columns (`player_id`, `event_time`, `event_type`, `duration_s`, `outcome`) so names, emails, chat text or any other extra column are never read into the store (FR-017), required columns `player_id`, `event_time`, `event_type` checked with `error: missing required column '<name>' in <path>`, unreadable or missing file as `InputError` with `error: cannot read <path>: <cause>` (depends on T009, T021)
- [X] T023 [US2] Add timestamp normalisation in `src/churn/ingest.py`: offset or `Z` converted to UTC; no offset interpreted in `ingest.naive_timezone` and counted as `naive_timezone_assumed`; unparseable or missing time dropped as `bad_time` (depends on T022)
- [X] T024 [US2] Add exact-duplicate removal (`exact_duplicate`), missing-ID drop (`missing_player_id`), future-time drop after `ingest.data_end_date` (`future_time`) and unknown-type drop against `ingest.allowed_event_types` (`unknown_event_type`) in `src/churn/ingest.py`, each counted by reason (depends on T023)
- [X] T025 [US2] Add flags in `src/churn/ingest.py`: `duration_s` negative or above `ingest.max_duration_s` kept with value null and `duration_flag` true (data-model.md: "Negative or above `ingest.max_duration_s`: kept, value nulled, `duration_flag` set"); `outcome` values other than win, loss, unknown mapped to `unknown` and counted as `outcome_remapped` (depends on T024)
- [X] T026 [US2] Add optional-field coverage rule in `src/churn/ingest.py`: keep `duration_s` and `outcome` only if non-null in at least `ingest.optional_field_min_coverage` (0.95) of cleaned rows; otherwise drop the column and record coverage and decision (depends on T025)
- [X] T027 [US2] Implement anonymisation in `src/churn/ingest.py`: HMAC-SHA256 of the raw ID with the salt, hex-truncated to 32 characters, salt from `CHURN_SALT` or git-ignored `.salt`, missing salt on real data raises `InputError`; hash while reading so the raw ID never reaches disk (research.md R7) (depends on T022)
- [X] T028 [US2] Write the `events` table and `reports/quality_report.json` in `src/churn/ingest.py`: drop and recreate the table each run; columns `player_hash`, `event_time` (UTC), `event_type`, `duration_s`, `duration_flag`, `outcome`; sorted by (player_hash, event_time, event_type); report fields per data-model.md (`balance_ok`, `data_end`, `data_origin`, `data_start`, `dropped`, `flagged`, `invalid_denominator`, `invalid_events`, `invalid_share`, `optional_fields`, `rows_in`, `rows_kept`); exit 2 if `balance_ok` is false; log row counts in and out via the T011 helper (depends on T024, T025, T026, T027)
- [X] T028a [US2] Compute `data_hash` in `src/churn/ingest.py`: SHA-256 (hex) over the cleaned events serialised as UTF-8 lines `player_hash|event_time(ISO, UTC)|event_type|duration_s|duration_flag|outcome`, one per row, in the table's sort order, with a null written as an empty field; store it as `data_hash` in `reports/quality_report.json` so the later `run.json` can record it (constitution Principle V) (depends on T028)
- [X] T029 [US2] Wire `churn ingest` in `src/churn/cli.py`: run ingest, then `evaluate_gate`, print gate output, apply `decide_exit`; end-to-end test in `tests/test_ingest.py` using `tests/fixtures/defects.csv` expecting exit 3 on gate failure and exit 2 on a missing file (depends on T019, T028a)

**Checkpoint**: `pytest tests/test_ingest.py` passes and `churn ingest` runs end to end on a raw file

---

## Phase 5: User Story 3 - Fall back to a labeled simulator (Priority: P2)

**Goal**: With `simulate: true`, generate deterministic synthetic events in the raw format, run them
through the same ingest and gate, label every output "simulated", and tolerate a gate failure.

**Independent Test**: `churn ingest --config tests/ci_config.yaml` exits 0, prints a SIMULATED banner, writes
reports with `"data_origin": "simulated"`, and a second run is byte-identical.

### Tests for User Story 3 ⚠️ write first, confirm they fail

- [X] T030 [P] [US3] Write failing `tests/test_simulate.py`: same config and seed give identical events; output passes ingest with zero unexpected drops; IDs carry the `sim_` prefix; overall churn rate within tolerance of `simulator.target_churn_rate`; players inactive recently churn more often than recently active ones (known structure); end-to-end run exits 0 even when a threshold fails and sets `simulate_override`; every report and console banner contains "simulated"; runtime under 5 minutes at CI size; licence check is PASS with measured `n/a` and reason `not applicable: simulated data`

### Implementation for User Story 3

- [X] T031 [US3] Implement the seeded generator in `src/churn/simulate.py` using NumPy and `seeds[0]`: per-player join day, base weekly activity rate and hidden engagement level driving a daily leave hazard calibrated to `simulator.target_churn_rate`; parameters `simulator.players`, `simulator.days`, `simulator.start_date` (research.md R9) (depends on T009, T030)
- [X] T032 [US3] Write simulator output to `data/simulated/events.csv` in the raw format of contracts/inputs.md with `sim_` IDs, plus a sidecar `data/simulated/SIMULATED.txt` stating the data is synthetic, and derive `ingest.data_end_date` from start date plus length (depends on T031)
- [X] T033 [US3] Label origin in `src/churn/ingest.py` and `src/churn/gate.py`: `data_origin` `simulated` in both reports, SIMULATED console banner, fixed documented demo salt allowed only for simulated data, licence check returns PASS with measured `n/a` and reason `not applicable: simulated data` for simulated origin (real data still fails on any empty field) (depends on T028, T017)
- [X] T034 [US3] Wire `simulate: true` in `src/churn/cli.py`: generate, ingest, gate, and apply `decide_exit` so a gate failure is reported but exits 0 (depends on T029, T032, T033)

**Checkpoint**: All three stories work; the fallback path runs offline

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T035 [P] Add `.github/workflows/ci.yml`: Python 3.11, `pip install -e .[dev]`, `ruff check` and `ruff format --check`, `pytest --cov` with failure under 85% on `config.py`, `ingest.py`, `gate.py`, `simulate.py`, smoke run `churn ingest --config tests/ci_config.yaml`
- [X] T036 [P] Add `scripts/check_tracked_files.py` and a CI step failing on any tracked file over 5 MB or under `data/` (except `data/README.md`)
- [X] T037 Run `ruff` and add module docstrings and type hints on public functions in `src/churn/*.py` (one-sentence single purpose per module)
- [X] T038 Run all quickstart.md scenarios 1 to 6 and record outcomes, including SC-006 runtime (under 5 minutes) and SC-004 byte comparison
- [X] T039 Update `specs/001-data-gate-ingest/plan.md` if any module or file listed there changed during implementation

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies; T006 needs T002
- **Foundational (Phase 2)**: needs Setup; blocks all stories
- **US1 (Phase 3)**: needs Foundational only
- **US2 (Phase 4)**: needs Foundational; T029 also needs US1 (T019)
- **US3 (Phase 5)**: needs US1 and US2 (it reuses ingest and the gate)
- **Polish (Phase 6)**: needs all stories

### Within Each Story

- Tests first and failing, then implementation
- `gate.py` tasks (T014 to T018) and `ingest.py` tasks (T022 to T028) edit one file each, so they run in order, not in parallel

### Parallel Opportunities

- Setup: T003, T004, T005 together
- Foundational: T008 alongside T007; T010 after T009
- US1: T012 and T013 together
- US2: T020 and T021 together; US1 and US2 test writing can overlap
- US3: T030 can start once Foundational is done
- Polish: T035 and T036 together

## Parallel Example: User Story 1 tests

```text
Task: "Write failing tests/test_gate.py (T012)"
Task: "Create licence fixtures in tests/fixtures/ (T013)"
```

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup, Phase 2 Foundational
2. Phase 3 US1; stop and validate with `pytest tests/test_gate.py tests/test_config.py`
3. The gate is the thing the Nov 22 decision needs, but it needs real events, so continue to US2 next

### Incremental Delivery

1. Setup + Foundational
2. US1 (gate) then US2 (ingest): together they answer "does this real sample pass?" (decision by 2026-11-22)
3. US3 (simulator) only if the real-data path fails the gate; build it early if no source is found by about 2026-11-18
4. Polish (CI, lint, quickstart) before the feature is considered done

## Notes

- [P] tasks touch different files with no dependency on incomplete tasks
- Commit after each task or logical group (initialise git first; `player-churn` is not yet a repository)
- Every threshold and window is read from config, never hard-coded (Principles II and VI)
- Never commit raw data; never write raw IDs after ingest

## Implementation notes (2026-11-12)

- Nothing is committed yet: `git init` was run (T006) and `uv.lock` generated, but no commit was made.
- T019: `decide_exit` only returns the exit code; `simulate_override` is set earlier, in `evaluate_gate`, from `settings.simulate`.
- A new module `src/churn/log.py` holds `log_rows` (re-exported by `cli.py`) to avoid a circular import between `cli.py` and `ingest.py`.
- Exact-duplicate removal compares the five raw text columns, so the same instant written in two time zones is kept as two rows.
- The default simulator size was raised from 6,000 to 15,000 players: at 6,000 the minimum active players per cutoff was 2,457, so the fallback data failed its own gate.
- Quickstart results: 98 tests pass with 97% coverage and ruff is clean; a 15,000-player simulated run passes all five checks in about 8 seconds (SC-006); two simulated runs give byte-identical reports (SC-004); unknown config key and missing input exit 2; a real sample with an empty licence record exits 3 (scenarios 1 to 5). Scenario 6 (no raw IDs in any file) is covered by `tests/test_ingest.py`. The GitHub Actions workflow has not been run (no remote).
