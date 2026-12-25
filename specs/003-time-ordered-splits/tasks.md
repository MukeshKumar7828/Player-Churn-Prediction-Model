---

description: "Task list for Time-Ordered Splits and Held-Out Players"
---

# Tasks: Time-Ordered Splits and Held-Out Players

**Input**: Design documents from `/specs/003-time-ordered-splits/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution Principle VII requires tests written from the definitions before
the code they verify; write each test task first and run it to see it fail before the
implementation task.

**Organization**: Grouped by user story. US1 (cutoff assignment) and US2 (held-out players) are
independent pure functions; US3 (checks, table, report, command, model inputs) combines them.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: US1, US2 or US3 (user story phases only)
- Paths are relative to `C:\Users\Mukes\projects\player-churn\`

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Branch for the feature

- [X] T001 Create and switch to git branch `003-time-ordered-splits` from `main` (the plan header names it; nothing is committed on it yet)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Split settings in config and the empty module every story extends

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T002 [P] Extend `tests/test_config.py` with failing tests: defaults `split.gap_days == 14`, `split.val_cutoffs == 2`, `split.test_cutoffs == 2`, `split.heldout_player_share == 0.2`; rejected with `ConfigError` "config:": "`split.gap_days` (14, >= max(14, `windows.horizon_days`))" violated (gap 7 with horizon 14, and gap 10 with `horizon_days: 7`), `val_cutoffs` 1, `test_cutoffs` 1, "`split.heldout_player_share` (0.2, in (0, 0.5])" violated by share 0, -0.1 and 0.6, unknown key `split.bogus`; share 0.5 accepted; the shipped `config.yaml` and `tests/ci_config.yaml` still load
- [X] T003 Add `Split(gap_days, val_cutoffs, test_cutoffs, heldout_player_share)` to `src/churn/config.py` (`DEFAULTS["split"]`, `Settings.split`, validation per T002 with messages naming the key) and a `split:` section with comments to `config.yaml` (depends on T002)
- [X] T004 Create `src/churn/splits.py` with the module docstring and `SPLIT_NAMES = ("train", "validation", "test", "heldout_test")` (contracts/splits.md), nothing else yet

**Checkpoint**: Config loads the split section; existing 212 tests still pass

---

## Phase 3: User Story 1 - Assign every row to a time-ordered split (Priority: P1) 🎯 MVP

**Goal**: Whole cutoffs go to train, validation or test in time order with gaps, from config.

**Independent Test**: `pytest tests/test_splits.py -k cutoffs` passes on paper-worked cutoff lists.

### Tests for User Story 1 ⚠️ write first, confirm they fail

- [X] T005 [P] [US1] Write failing tests in `tests/test_splits.py` for `assign_cutoffs(cutoffs, settings)`: 12 weekly cutoffs from 2026-01-29 give positions 1-6 `train`, 8-9 `validation`, 11-12 `test`, and positions 7 and 10 absent (dropped); unsorted input gives the same result; a cutoff exactly `gap_days` after the previous split's last cutoff is kept and one a day earlier is dropped (use a non-weekly list); `val_cutoffs: 3` moves one cutoff from train to validation and `gap_days: 21` drops two cutoffs per gap (SC-005); 6 weekly cutoffs (no train left) and 3 cutoffs raise `InputError` "not enough cutoffs for splits: <n> available, <m> needed"; no randomness: two calls are equal

### Implementation for User Story 1

- [X] T006 [US1] Implement `assign_cutoffs(cutoffs, settings) -> dict[date, str]` in `src/churn/splits.py` per data-model.md "Cutoff assignment": test = latest `test_cutoffs`; validation = latest `val_cutoffs` with "`first_test - c >= gap_days`"; train = every cutoff with "`first_validation - c >= gap_days`"; all others dropped; raise `InputError` when train is empty or there are fewer cutoffs than test plus validation, with <m> = test + validation + 1 + the cutoffs each gap removes at the configured cadence (depends on T004, T005)

**Checkpoint**: Cutoff assignment verified on its own

---

## Phase 4: User Story 2 - Hold out a fixed group of players (Priority: P1)

**Goal**: A fixed, seeded ~20% of players never appears in train or validation.

**Independent Test**: `pytest tests/test_splits.py -k heldout` passes.

### Tests for User Story 2 ⚠️ write first, confirm they fail

- [X] T007 [P] [US2] Write failing tests in `tests/test_splits.py` for `is_heldout(player_hash, seed, share)`: equals a hand-computed HMAC-SHA256 value for one fixed hash (key `split-heldout:0`, first 8 bytes big-endian / 2**64 compared with the share); share 0 holds out nobody and 0.5 about half; over 20,000 synthetic hashes the held-out share is within 0.01 of 0.2; the same seed gives the same choice and seed 1 a different set; the result does not depend on which other players exist

### Implementation for User Story 2

- [X] T008 [US2] Implement `is_heldout` in `src/churn/splits.py` with standard-library `hmac` and `hashlib` per research.md R3 (seed from `settings.seeds[0]` at the call site) (depends on T004, T007)

**Checkpoint**: Held-out selection verified on its own

---

## Phase 5: User Story 3 - Check the splits and hand them to models (Priority: P1)

**Goal**: Row assignment, checks, `splits` table, report, `churn split`, and `load_partitions`.

**Independent Test**: `pytest tests/test_splits.py tests/test_build.py` pass; `churn split` works end to end.

### Tests for User Story 3 ⚠️ write first, confirm they fail

- [X] T009 [P] [US3] Write failing tests in `tests/test_splits.py` for `build_splits(features, settings, quality, feature_report)` on a hand-made feature table (helper in the test file; 12 cutoffs, about 40 players, labels mixed per cutoff): each row's split matches the paper answer; held-out players' train and validation rows are absent and counted in `report["heldout"]["rows_dropped"]`, their test rows are `heldout_test`; report fields exactly as data-model.md "Split report" (`config`, `data_origin`, `splits`, `dropped_cutoffs`, `heldout`, `checks`, `rows_in`, `rows_out`) with `churn_rate` per split; a cutoff with no rows (present in the feature report, absent from the table) leaves every other cutoff's assignment unchanged
- [X] T010 [P] [US3] Write failing tests in `tests/test_splits.py` for each check, calling the check functions directly with corrupted assignments (SC-004): `check_one_split_per_row` fails on a duplicated (player, cutoff) with the count; `check_gap` fails when validation starts 7 days after train ends and passes when `test` and `heldout_test` share the same cutoffs (one period); `check_heldout_isolated` fails when a held-out player has a `train` row; `check_both_classes` fails naming the split that has only one label; `build_splits` raises `InputError` "split check '<name>' failed: <detail>" for a one-class validation split
- [X] T011 [P] [US3] Write failing tests in `tests/test_splits.py` for `load_partitions(con, settings)` on a store holding hand-made `features` and `splits` tables: returns `Partitions(train, validation, test, heldout_test, columns, imputer)`; every frame has `player_hash`, `cutoff`, `label` then `columns` in `feature_columns` order; no missing value remains; imputer medians equal the medians of the train rows alone (a validation value far from them does not move them) (SC-007)
- [X] T012 [P] [US3] Add failing end-to-end tests to `tests/test_build.py` (reuse the module `built` fixture and `make_config`): `churn split` exits 0 after ingest and build; table `splits` has columns `player_hash`, `cutoff`, `split`, is sorted and has no duplicate key; held-out players have no train or validation row (SC-002); held-out share within 0.05 of 0.2 on CI data (400 players; the 0.02 bound of SC-003 is checked in T023); stdout has `SIMULATED`; two runs give identical report bytes and table (SC-006); report `checks` all `passed`; `churn split` before `churn build` on a fresh folder exits 2 with "run 'churn build' first"; changing `windows.horizon_days` to 7 without rebuilding exits 2 with "run 'churn build' again"

### Implementation for User Story 3

- [X] T013 [US3] Implement the four checks in `src/churn/splits.py` returning `leakage.CheckResult` named `one_split_per_row`, `gap`, `heldout_isolated`, `both_classes` per data-model.md "Checks" (`test` and `heldout_test` count as one period for `gap`) (depends on T006, T010)
- [X] T014 [US3] Implement `build_splits(features, settings, quality, feature_report) -> (assignment, report)` in `src/churn/splits.py`: assign cutoffs with `assign_cutoffs` over the dates in `feature_report["cutoffs"]` (so cutoffs with no rows still count for the gaps), mark players with `is_heldout(player_hash, settings.seeds[0], share)`, drop held-out train and validation rows, label held-out test rows `heldout_test`, sort by (`cutoff`, `player_hash`), run all checks and raise `InputError` "split check '<name>' failed: <detail>" on the first failure, build the report; log row counts with `log_rows` (depends on T008, T013, T009)
- [X] T015 [US3] Implement in `src/churn/splits.py`: `read_feature_report(settings)` and the stale check (compare `activity_days`, `horizon_days`, `feature_columns` with config; `InputError` "features were built with different windows: run 'churn build' again"); `read_features(con)` raising `InputError` "features table is missing or empty: run 'churn build' first", and the same stale-features error when the table's columns or row count differ from `feature_columns` and `rows_total` in the feature report; `write_splits_table(con, assignment)` (drop and recreate `splits`, `cutoff` as DATE); `write_split_report(report, settings)` (sorted keys, two-space indent, trailing newline) (depends on T014)
- [X] T016 [US3] Implement `Partitions` (frozen dataclass) and `load_partitions(con, settings)` in `src/churn/splits.py`: join `features` to `splits`, order columns as `feature_columns`, fit `features.Imputer` on train only and apply to all four frames (depends on T015, T011)
- [X] T017 [US3] Add `churn split --config PATH` to `src/churn/cli.py` with `run_split(settings)`: `open_store`, `read_quality`, read and check the feature report, `build_splits`, write table and report, print per-split cutoff range, rows, players and churn rate, dropped cutoffs, held-out summary, checks and the `SIMULATED` banner; exit 2 on `ConfigError`/`InputError` as the other commands (depends on T015, T012)
- [X] T017a [US3] Write failing `tests/test_runinfo.py`, then implement `write_run_info(step, settings, config_path, quality, started)` in `src/churn/runinfo.py` writing `reports/run_<step>.json` with fields `step`, `config`, `config_path`, `data_hash`, `git_commit` ("unknown" outside a repository), `seeds`, `versions` (Python, duckdb, pandas, numpy, pyyaml, scikit-learn, scipy), `wall_clock_s`, `data_origin` (sorted keys, two-space indent, trailing newline); call it at the end of `run_ingest`, `run_build` and `run_split` in `src/churn/cli.py`; assert in `tests/test_build.py` that all three files exist after the end-to-end run (constitution Principle V; data-model.md "Run record") (depends on T017)

**Checkpoint**: All three stories work; `churn ingest`, `churn build`, `churn split` run end to end

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T018 [P] Add `churn split --config tests/ci_config.yaml` after the build smoke step in `.github/workflows/ci.yml`
- [X] T019 [P] Add `splits`, `heldout_test`, `gap` and `Partitions` to `GLOSSARY.md`
- [X] T020 Run `ruff format .` and `ruff check .`; type hints and docstrings on the public functions of `src/churn/splits.py`
- [X] T021 Search `src/churn/splits.py` for literals 2, 14 and 0.2 used as split settings and move any into config-driven values (FR-013); record the result in the Notes section
- [X] T022 Run `pytest --cov=churn --cov-fail-under=85` and confirm `splits.py` is at or above 85% (constitution quality gate), adding tests for uncovered branches
- [X] T023 Run quickstart.md scenarios 1 to 6 on the default 15,000-player simulated data, including SC-008 timing, the SC-006 determinism comparison (excluding `run_*.json`) and the SC-003 held-out share within 0.02 of 0.2, and record outcomes in the Notes below
- [X] T024 Update `specs/003-time-ordered-splits/plan.md` if any module or file listed there changed

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none
- **Foundational (Phase 2)**: needs Setup; blocks all stories
- **US1 (Phase 3)** and **US2 (Phase 4)**: need Foundational only; independent of each other
- **US3 (Phase 5)**: needs US1 (T006) and US2 (T008)
- **Polish (Phase 6)**: needs all stories

### Within Each Story

- Tests first and failing, then implementation
- `src/churn/splits.py` tasks (T004, T006, T008, T013-T016) edit one file, so they run in order
- `tests/test_splits.py` tasks (T005, T007, T009-T011) also edit one file: mark [P] only against tasks in other files

### Parallel Opportunities

- Foundational: T002 alongside T004
- US1 and US2 test writing (T005, T007) can overlap with each other in time, but they share `tests/test_splits.py`; write them one after the other
- US3: T012 (`tests/test_build.py`) alongside T009-T011 (`tests/test_splits.py`)
- Polish: T018 and T019 together

## Parallel Example: User Story 3 tests

```text
Task: "Write failing build_splits tests in tests/test_splits.py (T009)"
Task: "Add failing end-to-end tests to tests/test_build.py (T012)"
```

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 and Phase 2
2. Phase 3 (US1): stop and validate with `pytest tests/test_splits.py -k cutoffs`
3. Splits are only usable once rows are assigned and checked, so continue to US2 and US3

### Incremental Delivery

1. Config and module skeleton
2. US1 cutoff assignment, then US2 held-out players (pure functions, fast tests)
3. US3: checks, table, report, `churn split`, `load_partitions`: what the model features will read
4. Polish: CI, glossary, lint, coverage, quickstart

## Notes

- [P] tasks touch different files with no dependency on incomplete tasks
- Commit after each phase on branch `003-time-ordered-splits`
- No randomness in split assignment; the held-out hash is the only seeded step
- Models, thresholds, calibration and evaluation are out of scope (spec)
- Known gap (constitution quality gates): CI must run `churn all`; no such command exists yet. It belongs to a later feature that chains the steps; until then CI runs each step.
- Analysis 2026-12-10 applied: C1 (held-out share must be above 0), C2 (gap at least 14 days), C3 (run records, T017a), H1, U1, U2, L1, L2

## Implementation notes (2026-12-10)

- T021: `src/churn/splits.py` has no split settings as literals. Remaining numbers are structural:
  `2 * per_gap` (two gaps), `nunique() < 2` (two classes), `2**64` (hash scale). The 14-day floor
  lives once, as `MIN_GAP_DAYS` in `config.py`, citing Principle IV.
- T022: 257 tests pass; total coverage 98%; `splits.py` 97%, `runinfo.py` 94%. ruff check and
  format clean.
- T023, default data (15,000 players, 12 cutoffs, 112,039 rows):
  - Train 2026-01-29..03-05 (50,847 rows, churn 0.275); validation 03-19..03-26 (14,251, 0.339);
    test 04-09..04-16 (10,444, 0.329); held-out test (2,649, 0.333). Dropped gap cutoffs 03-12 and
    04-02.
  - Rows: 78,191 kept + 17,960 in gaps + 15,888 held-out train/validation rows = 112,039 in.
  - Held-out share 0.196, within 0.02 of 0.2 (SC-003). `churn split` 3.1 s (SC-008).
  - Held-out players in train or validation: 0; duplicate keys: 0 (SC-002).
  - Two runs: identical report bytes and table (SC-006). Partitions: no missing values; imputation
    medians equal the training medians (SC-007).
  - `val_cutoffs: 3`: train drops from 6 to 5 cutoffs, no code edit (SC-005).
  - Errors, all exit 2: `gap_days: 7`; horizon changed without rebuild; split before build.
- Changed from the design: `dropped_cutoffs` lists `{cutoff, rows}` so the row accounting adds up;
  run records are written by `main` after each successful command and are git-ignored
  (`reports/run_*.json`), because time and commit change every run.
- Tests adjusted: `test_labels.py` horizon-30 cases now set `split.gap_days: 30` (the gap must be
  at least the horizon); ingest determinism tests skip `run_*.json`.
