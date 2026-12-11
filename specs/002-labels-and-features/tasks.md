---

description: "Task list for Churn Labels and Leakage-Free Features"
---

# Tasks: Churn Labels and Leakage-Free Features

**Input**: Design documents from `/specs/002-labels-and-features/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution Principle VII requires tests written from the definitions before the
code they verify; write each test task first and confirm it fails (run it and see it fail) before the
implementation task.

**Organization**: Grouped by user story. US1 (labels) and US2 (features) both build on the shared
windows module; US2's table build joins US1's labels; US3 (leakage checks) reuses US2's feature code.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: US1, US2 or US3 (user story phases only)
- Paths are relative to `C:\Users\Mukes\projects\player-churn\`

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Dependency and test helper

- [X] T001 Add `scikit-learn>=1.5` to `dependencies` in `pyproject.toml`, run `pip install -e ".[dev]"` in `.venv`, then refresh the lock with `.venv/Scripts/uv.exe lock` (research.md R9)
- [X] T002 [P] Create `tests/helpers.py` with `make_events_con(rows)`: an in-memory DuckDB connection holding table `events (player_hash VARCHAR, event_time TIMESTAMP, event_type VARCHAR, duration_s BIGINT, duration_flag BOOLEAN, outcome VARCHAR)` filled from tuples, for hand-made logs

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared windows, new config keys, store access, and the two per-build checks that `build_feature_table` calls

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T003 [P] Write failing `tests/test_windows.py`: `cutoff_schedule` gives the same results the gate tests already expect (first = data start + 28 days, weekly, last = data end + 1 day - 14 days, empty when too short); `activity_window(t, 28)` is `[t-28d, t)` and `outcome_window(t, 14)` is `[t, t+14d)`; `store_cutoffs(con, data_end, settings)` reads the earliest event date from table `events`; `require_cutoffs` raises `InputError` "no valid cutoffs: data spans <n> days, needs more than <activity+horizon>" when the list is empty
- [X] T004 Implement `src/churn/windows.py` (`cutoff_schedule` moved from `gate.py`, `activity_window`, `outcome_window`, `store_cutoffs`, `require_cutoffs`) and change `src/churn/gate.py` to import `cutoff_schedule` and use `store_cutoffs`, keeping `from churn.gate import cutoff_schedule` working; `tests/test_gate.py` and `tests/test_windows.py` must pass (depends on T003)
- [X] T005 [P] Extend `tests/test_config.py` with failing tests: new defaults `bootstrap.resamples == 1000`, `leakage.suspicious_auc == 0.95`, `leakage.reviewed_features == ()`; allow-list entry needs non-empty `feature`, non-empty `reason` and an ISO date `reviewed` and rejects unknown keys inside an entry; `windows.feature_days` must contain `windows.activity_days` and its smallest value must be below `activity_days`; the shipped `config.yaml` still loads
- [X] T006 Add to `src/churn/config.py` the settings `Bootstrap(resamples)` and `Leakage(suspicious_auc, reviewed_features)` with validation per T005, add `bootstrap` and `leakage` sections to `config.yaml` (with a commented example allow-list entry), keeping strict unknown-key rejection (depends on T005)
- [X] T007 [P] Write failing `tests/test_build.py` store tests: `open_store(settings)` raises `InputError` "cannot read <path>: run 'churn ingest' first" when the DuckDB file is missing, "events table is empty" when table `events` has no rows, and `read_quality(settings)` raises `InputError` naming `quality_report.json` when it is missing
- [X] T008 Implement `open_store(settings) -> duckdb connection` and `read_quality(settings) -> dict` in `src/churn/ingest.py` per T007 (depends on T006, T007)
- [X] T009 [P] Write failing `tests/test_leakage.py` for the per-build checks: `CheckResult(name, passed, detail)` is a frozen dataclass; `check_unique_key(table)` passes when (`player_hash`, `cutoff`) has no duplicates and fails with "<n> duplicate (player, cutoff) keys"; `check_finite(table, columns)` fails on NaN or infinity and names the first offending feature and the count, passes otherwise
- [X] T010 Implement `CheckResult`, `check_unique_key` and `check_finite` in `src/churn/leakage.py` (depends on T009)
- [X] T011 Add the `build` subcommand to `src/churn/cli.py`: `churn build --config PATH` (default `config.yaml`), dispatching to `run_build(settings)` (raises `NotImplementedError` until T021), with the same `ConfigError`/`InputError` to exit 2 handling as `ingest` (depends on T006, T008)

**Checkpoint**: Shared windows, config and store access ready; existing 98 tests still pass

---

## Phase 3: User Story 1 - Build the churn label and the eligible player rows (Priority: P1) 🎯 MVP

**Goal**: For every weekly cutoff, one row per active player with the churn label, using the shared
cutoff schedule, with window lengths and horizon read from config.

**Independent Test**: Run `pytest tests/test_labels.py`: boundary cases match their paper answers
and changing the horizon from 14 to 7 or 30 changes labels and the last cutoff with no code edit.

### Tests for User Story 1 ⚠️ write first, confirm they fail

- [X] T012 [P] [US1] Write failing `tests/test_labels.py` using `tests/helpers.py`: events at t - 29d (no row), t - 28d (row; active), t (belongs to the outcome window so label 0), t + 13d (label 0), t + 14d (label 1: "an event exactly at `t + horizon_days` does not count"), and a player with no later event (label 1); a player whose first event is at or after t has no row; (player, cutoff) unique across several cutoffs; a cutoff with no active players gives an empty result, not an error; rows sorted by (`cutoff`, `player_hash`); horizon 7 and 30 in config change labels and the last valid cutoff; label rule verbatim: "1 if no event in `[t, t + horizon_days)`; an event exactly at `t` makes it 0"

### Implementation for User Story 1

- [X] T013 [US1] Implement `src/churn/labels.py`: `label_rows(con, cutoff, settings)` returning DataFrame `player_hash`, `cutoff`, `label` (players with an event in `[t - activity_days, t)`, label 1 if none in `[t, t + horizon_days)`), and `all_label_rows(con, settings, data_end)` over `store_cutoffs` with `require_cutoffs`, sorted; window bounds come only from `windows.activity_window` and `windows.outcome_window` (depends on T004, T012)
- [X] T014 [US1] Verify no window length is hard-coded: search `src/churn/windows.py` and `src/churn/labels.py` for the literals 7, 14 and 28 and move any found into config-driven values; record the result in the Notes section; `features.py` is checked later in T030a (depends on T013)

**Checkpoint**: `pytest tests/test_labels.py` passes; labels verified independently

---

## Phase 4: User Story 2 - Compute features that cannot see the future (Priority: P1)

**Goal**: A fixed, ordered feature set per row computed only from events strictly before the cutoff,
a reusable training-only imputer, the `features` table, the feature report, and `churn build`.

**Independent Test**: `pytest tests/test_features.py tests/test_build.py` pass; every feature equals
its hand-computed value and `churn build` produces identical tables on two runs.

### Tests for User Story 2 ⚠️ write first, confirm they fail

- [X] T015 [P] [US2] Write failing `tests/test_features.py` on a tiny hand-computed log: every column of data-model.md for each case (single-event player with `low_history` 1, gap_max 0 and trend defined; long gap; first event at the data start with `tenure_censored` 1; no durations so `mean_duration` NULL and `duration_missing` 1; no decided matches so `win_rate` NULL and `outcome_missing` 1; weekend share on Saturday and Sunday UTC; events at t - 7d, t - 14d and t - 28d counted by `[t-W, t)`; several events on one day count once in `active_days`); `feature_columns(...)` order and names with defaults (16 columns exactly as in data-model.md) and with `feature_days [7, 14, 21]`, `activity_days 21`; optional columns dropped when `quality["optional_fields"]` says not kept; `history_before(cutoff)` is the only relation selected from; `Imputer.fit` uses only the rows passed, `apply` fills only NULLs in `mean_duration` and `win_rate`, raises when a median is undefined, and leaves no NULL
- [X] T016 [P] [US2] Add failing end-to-end tests to `tests/test_build.py`: run `churn ingest` then `churn build` on the simulated `tests/ci_config.yaml`-style config in a temp dir; exit 0; table `features` has columns `player_hash`, `cutoff`, `label` then `feature_columns` in order; 12 cutoffs; (player, cutoff) unique; no non-finite value; base rate within 0.03 of 0.30; `reports/feature_report.json` has sorted keys and fields `activity_days`, `base_rate`, `checks`, `cutoffs`, `data_origin` ("simulated"), `dropped_features`, `feature_columns`, `horizon_days`, `rows_total`; stdout has `SIMULATED`; two builds give identical report bytes and table; horizon 7 changes labels and number of cutoffs; missing store exits 2 with "run 'churn ingest' first"; a span too short for any cutoff exits 2 naming the span and the minimum

### Implementation for User Story 2

- [X] T017 [US2] In `src/churn/features.py` implement `feature_columns(settings, quality)` (names from config windows, trend `trend_{S}_vs_prev_{A-S}`, optional columns dropped when `quality["optional_fields"][...]["kept"]` is false) and `history_before(cutoff)` returning the single SQL relation of events with `event_time < cutoff` (depends on T006, T015)
- [X] T018 [US2] In `src/churn/features.py` implement `compute_features(con, cutoff, settings, columns)`: one query per cutoff over `history_before(cutoff)` only, producing the recency, frequency, trend, engagement shape, experience, tenure and flag columns exactly as data-model.md ("only `mean_duration_{A}d` and `win_rate_{A}d` may be NULL before imputation"; weekend = Saturday or Sunday UTC; gap 0 for a single event) (depends on T017)
- [X] T019 [US2] In `src/churn/features.py` implement `Imputer` (`fit(train_rows)` medians over non-NULL training values of `mean_duration_{A}d` and `win_rate_{A}d`; `apply(rows)` fills NULLs; raises `InputError` when a median is undefined) (depends on T018)
- [X] T020 [US2] In `src/churn/features.py` implement `build_feature_table(con, settings, quality)` (labels from `all_label_rows` joined to `compute_features` per cutoff, sorted by (`cutoff`, `player_hash`), `check_unique_key` and `check_finite` raising `InputError` "<n> duplicate (player, cutoff) keys" and "feature '<name>' has <n> non-finite values"), `write_features_table(con, table)` (drop and recreate table `features`), and `write_feature_report(...)` (sorted keys, two-space indent, trailing newline, fields from T016); log row counts in and out per step with `log_rows` (depends on T010, T013, T018)
- [X] T021 [US2] Wire `run_build` in `src/churn/cli.py`: `open_store`, `read_quality`, `build_feature_table`, write table and report, print the cutoff table, base rate and checks run, `SIMULATED` banner when `data_origin` is simulated, return 0 (depends on T011, T020, T016)

**Checkpoint**: `churn ingest` then `churn build` works end to end on the simulated data

---

## Phase 5: User Story 3 - Prove the pipeline has no leakage (Priority: P1)

**Goal**: The mutation, sensitivity, label-isolation, shuffled-label and suspicious-feature checks as
reusable functions, tested on the simulated data, with the suspicious-feature allow-list.

**Independent Test**: `pytest tests/test_leakage.py`: every check passes on correct data and fails on
a deliberately leaky variant.

### Tests for User Story 3 ⚠️ write first, confirm they fail

- [X] T022 [P] [US3] Extend `tests/test_leakage.py` with failing tests on a small simulated store: `check_future_mutation` passes for modes `delete`, `duplicate`, `shift_later` and fails for a deliberately leaky `feature_fn` that reads events at or after the cutoff (the check must be able to fail); `check_sensitivity` passes (a pre-cutoff mutation changes at least one feature) and reports failure for a feature function that ignores its inputs; `check_label_isolation` passes (labels identical after duplicating every pre-cutoff event one hour earlier); `check_shuffled_labels` passes for each of seeds 0 to 4 with a simple scorer fitted on the training labels (1-nearest-neighbour) on a time-ordered train and validation split of the simulated rows and fails with a `fit_score` that reads the validation labels; `check_suspicious_features` fails for a column that copies `label` (AUC above 0.95), is not fooled by direction (AUC 0.04 also fails), passes after a valid allow-list entry (non-empty reason, ISO date) and still fails for an entry with an empty reason

### Implementation for User Story 3

- [X] T023 [US3] In `src/churn/leakage.py` implement the event mutation helpers that return a mutated in-memory copy of table `events`: `future` modes `delete`, `duplicate`, `shift_later` (events at or after the cutoff, shift 30 days later) and `past` modes (delete one event of each active player; duplicate every pre-cutoff event one hour earlier) (depends on T010, T022)
- [X] T024 [US3] In `src/churn/leakage.py` implement `check_future_mutation`, `check_sensitivity` and `check_label_isolation` per contracts/leakage.md, each taking an optional `feature_fn` defaulting to `features.compute_features` so tests can inject a leaky variant (depends on T018, T023)
- [X] T025 [US3] In `src/churn/leakage.py` implement the player-level bootstrap helper (draw players with replacement taking all of a player's rows, seeded, `bootstrap.resamples` resamples) and `check_shuffled_labels(train, val, fit_score, seed, resamples)` using scikit-learn `average_precision_score`, passing when the validation base rate lies inside the 2.5th to 97.5th percentile bootstrap interval of the validation average precision (constitution v1.0.2) (depends on T001, T024)
- [X] T026 [US3] In `src/churn/leakage.py` implement `check_suspicious_features(val, columns, settings)` using `roc_auc_score` as `max(auc, 1 - auc)` per feature, failing for any feature above `leakage.suspicious_auc` unless `leakage.reviewed_features` holds a valid entry (depends on T006, T025)
- [X] T027 [US3] Wire the per-build checks into `churn build` in `src/churn/features.py` and `src/churn/cli.py`: the report's `checks` records `unique_key` and `non_finite` as `passed` and `suspicious_feature` as `skipped: no validation partition` unless a validation partition is supplied to `build_feature_table`, in which case a failing check raises `InputError` "suspicious feature '<name>' (AUC <x>) is not in leakage.reviewed_features"; extend `tests/test_build.py` for both outcomes (depends on T021, T026)

**Checkpoint**: All three stories work; the leakage checks pass on correct data and fail on leaky variants

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T028 [P] Add `churn build --config tests/ci_config.yaml` after the ingest smoke step in `.github/workflows/ci.yml`
- [X] T029 Run `ruff format .` and `ruff check .`; add module docstrings and type hints to the new public functions in `src/churn/windows.py`, `labels.py`, `features.py` and `leakage.py`
- [X] T030a Search `src/churn/features.py` for the literals 7, 14 and 28 and move any found into config-driven values, so changing windows or the horizon in config needs no code edit (FR-018, SC-006); record the result in the Notes section
- [X] T030 Run `pytest --cov=churn --cov-fail-under=85` and confirm `labels.py` and `features.py` are each at or above 85% (constitution quality gate), adding tests for any uncovered branch
- [X] T031 Run all quickstart.md scenarios 1 to 6, including the SC-009 timing on the default 15,000-player simulated config and the SC-008 determinism comparison, and record outcomes in the Notes below
- [X] T032 Update `specs/002-labels-and-features/plan.md` if any module or file listed there changed, and refresh `uv.lock` if dependencies changed

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies; T001 before any task importing scikit-learn
- **Foundational (Phase 2)**: needs Setup; blocks all stories
- **US1 (Phase 3)**: needs Foundational
- **US2 (Phase 4)**: needs Foundational; T020 also needs US1's T013 (labels)
- **US3 (Phase 5)**: needs US2's feature code (T018); T027 needs T021
- **Polish (Phase 6)**: needs all stories

### Within Each Story

- Tests first and failing, then implementation
- `features.py` tasks (T017 to T020) and `leakage.py` tasks (T010, T023 to T026) edit one file each, so they run in order, not in parallel
- `tests/test_build.py` (T007, T016, T027) and `tests/test_leakage.py` (T009, T022) also grow in order

### Parallel Opportunities

- Setup: T001 and T002 together (different files)
- Foundational: T003, T005, T007, T009 (four test files) together; T004 and T006 can follow in parallel once their tests exist
- US1: T012 alone, but it can overlap with US2 test writing (T015, T016)
- US2: T015 and T016 together
- US3: T022 can start as soon as T018 exists
- Polish: T028 alongside T029

## Parallel Example: Foundational tests

```text
Task: "Write failing tests/test_windows.py (T003)"
Task: "Extend tests/test_config.py with failing tests (T005)"
Task: "Write failing tests/test_build.py store tests (T007)"
Task: "Write failing tests/test_leakage.py per-build checks (T009)"
```

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup, Phase 2 Foundational
2. Phase 3 US1; stop and validate with `pytest tests/test_labels.py`
3. Labels are the foundation, but the table is only useful once features exist, so continue to US2

### Incremental Delivery

1. Setup + Foundational (windows shared with the gate, config, store access)
2. US1 labels, then US2 features and `churn build`: the table the modeling features will read
3. US3 leakage checks: required before any result is published (Principle I)
4. Polish: CI, lint, coverage, quickstart run

## Notes

- [P] tasks touch different files with no dependency on incomplete tasks
- Commit after each task or logical group (the repository exists; feature 001 is already committed)
- Every window length, horizon and cadence comes from config (Principles II and VI)
- Features read events only through `history_before(cutoff)`; labels read only the outcome window
- Splits, models and evaluation are out of scope (spec)

## Implementation notes (2026-11-30)

- Tests were written first and seen to fail at import (modules missing). After implementation one
  test failed (the leaky variant did not react to `shift_later`); the variant was fixed.
- Result: 203 tests pass, total coverage 98%, `labels.py` 100%, `features.py` 99%, ruff clean.
- T014 and T030a: no literal 7, 14 or 28 in `windows.py`, `labels.py`, `features.py` or
  `leakage.py`.
- T027: `churn build` supplies no validation partition (splits do not exist), so the passing and
  failing suspicious-feature paths are exercised through the Python API only.
- T031 on the default simulated data: build takes about 5 s; 112,039 rows, 12 cutoffs, base rate
  0.300003; two builds give identical table hash and report bytes; horizon 7 gives more cutoffs and
  a different base rate; a missing store exits 2.
- Changed from the plan: the short-span message says "needs at least" (a span equal to activity
  plus horizon yields one cutoff).
- T022 deviation: the scorer is 1-nearest-neighbour fitted on training labels. A fixed scorer such
  as `days_since_last_event` ignores the shuffled labels and fails on correct data.

### Resolved 2026-11-30: shuffled-label rule with real models

The single-shuffle rule written into T022 and T025 rejected correct logistic regression and gradient
boosting runs. With the owner's approval it was replaced (constitution 2.0.0, research.md R10):
`check_shuffled_labels(train, val, fit_score, seed, shuffles)` judges the mean ROC-AUC over at least
50 shuffles. `player_bootstrap` was removed; `bootstrap.resamples` stays in config for the
evaluation feature. T022 and T025 describe the earlier rule and are kept as history.

Also noted: the strongest single feature on the last three cutoffs is `events_14d` with ROC-AUC
0.939, close to the 0.95 limit.
