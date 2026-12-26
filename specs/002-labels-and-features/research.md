# Research: Churn Labels and Leakage-Free Features

No NEEDS CLARIFICATION remain; the three clarifications from the spec session are applied. Items
below record the choices the spec left to design.

## R1. Shared windows module

- **Decision**: Move `cutoff_schedule` out of `gate.py` into new `windows.py`, and add the window
  boundary helpers (`activity_window(t)`, `outcome_window(t)`) there. `gate.py` imports from it; its
  behavior and tests do not change.
- **Rationale**: Spec FR-004 and Principle II: one definition of cutoffs and windows, so the gate and
  the feature table can never disagree.
- **Alternatives**: Duplicate the schedule in `labels.py` (drift risk); import from `gate.py`
  (labels would depend on the gate).

## R2. Single history filter

- **Decision**: `features.history_before(cutoff)` returns the one SQL relation
  `SELECT ... FROM events WHERE event_time < :cutoff`. Every feature expression selects from it and
  from nothing else. The mutation test targets this function by construction.
- **Rationale**: Principle I and TRD Section 4. One place to audit.
- **Alternatives**: Per-feature filters (easy to get one wrong).

## R3. Feature names from config, order fixed in one constant

- **Decision**: `feature_columns(settings, quality)` is the single function that builds the ordered list (there is no
  module-level constant) from the config windows: for each window `W`
  in `windows.feature_days` an `events_{W}d` column; names with the activity window `A` use `A`
  (`active_days_{A}d`, `gap_max_{A}d`, `mean_duration_{A}d`, `weekend_share_{A}d`, `win_rate_{A}d`);
  trend is `trend_{S}_vs_prev_{A-S}` where `S` is the smallest feature window. With defaults this gives
  exactly the TRD names. Config validation requires `activity_days` in `feature_days`, and the
  smallest feature window below `activity_days`.
- **Rationale**: FR-011 (one ordered list) and FR-018 (windows from config).
- **Alternatives**: Hard-coded 7, 14, 28 names (breaks when config changes).

## R4. Optional features, all or nothing

- **Decision**: Read `optional_fields.duration_s.kept` and `optional_fields.outcome.kept` from
  `reports/quality_report.json` (feature 001's output). If duration is not kept, drop
  `mean_duration` and `duration_missing`; if outcome is not kept, drop `win_rate` and `outcome_missing`.
  The feature report lists the dropped features.
- **Rationale**: FR-009 and TRD Section 4; the 95% rule was already applied at ingest.
- **Alternatives**: Recompute coverage from the events table (flagged durations were nulled, so it
  would disagree with ingest).

## R5. Raw versus imputed values

- **Decision**: `churn build` writes unimputed features. Only `mean_duration` and `win_rate` can be
  NULL (when a player has no durations or no decided matches in the window); their `*_missing` flags
  record it. `Imputer.fit(train_rows)` computes medians over non-NULL training values;
  `Imputer.apply(rows)` fills NULLs with those medians and raises if a median is undefined.
- **Rationale**: Splits do not exist yet (spec assumption), and imputation must see training rows only
  (FR-010). Storing raw values keeps the table independent of any split.
- **Alternatives**: Impute at build time on all rows (leaks across splits); impute inside each model
  (duplicated, can drift).

## R6. Definitions of the individual features

- **Decision** (all from TRD Section 4, windows from config; `t` = cutoff at UTC midnight; times in
  days as floats):
  `days_since_last_event` = t minus latest event in the activity window; `days_since_first_event_in_window`
  = t minus earliest event in the window; `events_{W}d` = events in `[t-W, t)`; `active_days_{A}d` =
  distinct UTC dates with an event in the window; trend = `events_S/S - (events_A - events_S)/(A-S)`;
  `gap_max_{A}d` = longest gap between consecutive events in the window (0 for one event);
  `mean_duration` = mean of non-NULL durations in the window; `weekend_share` = share of window events
  on Saturday or Sunday (UTC); `win_rate` = wins / (wins + losses) in the window; `tenure_days` = t minus
  the earliest event ever seen before t; flags: `low_history` (exactly one event in the window),
  `duration_missing`, `outcome_missing`, `tenure_censored` (earliest event falls on the data start date).
- **Rationale**: Principle II, verbatim.
- **Alternatives**: none; definitions are fixed.

## R7. Where results live

- **Decision**: Table `features` in the existing DuckDB file with columns `player_hash`, `cutoff`
  (DATE), `label`, then the feature columns in `feature_columns` order; rows sorted by (`cutoff`,
  `player_hash`). `reports/feature_report.json` holds counts per cutoff, base rate, feature list,
  dropped optional features, `data_origin`, and which checks ran or were skipped. Both rebuilt from
  scratch each run.
- **Rationale**: Files in, files out; idempotent; deterministic (SC-008).
- **Alternatives**: Parquet export (not needed yet).

## R8. Leakage mutations

- **Decision**: `leakage.py` builds a mutated copy of the events in a separate in-memory DuckDB:
  `future` mutations act on events with `event_time >= t` (delete, duplicate, or shift 30 days later);
  `past` mutations act on events before `t` (delete one event of each active player to prove
  sensitivity); label-isolation duplicates every pre-cutoff event one hour earlier, which cannot change
  who is active or the outcome window. Each check compares per-cutoff results and returns a
  `CheckResult(name, passed, detail)`.
- **Rationale**: FR-014 to FR-016; mutations are applied per cutoff because features at later cutoffs
  may legitimately see earlier mutated events.
- **Alternatives**: Mutate the whole table and compare all cutoffs (false failures).

## R9. Metrics via scikit-learn

- **Decision**: Add `scikit-learn` and use `roc_auc_score` and `average_precision_score`.
- **Rationale**: Correct handling of ties; already in the TRD stack and needed by the modeling feature;
  avoids hand-rolled metric bugs.
- **Alternatives**: Hand-written NumPy metrics (risk of subtle tie errors).

## R10. Shuffled-label check

- **Amendment** (2026-12-25): the random labels are now half ones and half zeros, not permutations
  of the real labels. Found on a real dataset (Lichess, churn rate 0.59), where the check failed
  below chance (0.490) before any model was scored. Mean ROC-AUC followed the label rate: 0.494 at
  0.593, 0.502 at 0.500, 0.512 at 0.407. With balanced labels, flipping every label is equally
  likely and reverses the ranking, so the expected value is 0.5.
- **Second step, same day**: balancing alone left chance failures (2 of 20 repeats on the fixture).
  Each labelling is now scored with its flip and the interval is taken over pair means. Because a
  clean pair averages 0.5 almost exactly, a tolerance of 0.005 absorbs numerical ties. The value
  was fixed before rerunning any dataset.

- **Decision** (2026-11-30, constitution 2.0.0): `check_shuffled_labels(train, val, fit_score, seed,
  shuffles)` refits on `shuffles` (at least 50) permutations of the training labels and passes when
  the 95% t-interval of the mean validation ROC-AUC contains 0.5.
- **Rationale**: A model fitted on shuffled labels still ranks rows along some mix of informative
  features, so one run can score far above or below chance. Over many shuffles the two directions
  cancel for ROC-AUC (a reversed ranking scores 1 minus the original), so the mean sits near 0.5.
  They do not cancel for PR-AUC: on clean default data the mean PR-AUC of logistic regression was
  0.40 against a base rate of 0.33. This departs from the PRD success metric ("PR-AUC falls to the
  base rate").
- **Evidence** (simulated data; share of 2,000 trials giving the right answer with 50 shuffles drawn
  from 200 recorded runs on small data and 100 on default data, so trials overlap and figures are
  approximate; a leak is that share of validation rows, with labels, added to training):

  | Data, model | Clean passes | 1% leak caught | 5% leak caught |
  |-------------|--------------|----------------|----------------|
  | Default, logistic regression | 99% | 100% | 100% |
  | Default, gradient boosting | 96% | 100% | 100% |
  | Small, logistic regression | 98% | 14% | 100% |
  | Small, gradient boosting | 92% | 99% | 100% |
  | Small, 1-nearest-neighbour | 94% | 98% | 100% |

- **Limits**: only one leak type was measured; leaking features are the job of the mutation and
  suspicious-feature checks. A correct pipeline fails about 5% of the time by construction; the seed
  comes from config and is never swapped to obtain a pass. The neural network was not measured.
- **Alternatives**: one shuffle with a player-level bootstrap on PR-AUC (the earlier rule; rejected
  logistic regression 8 of 10 times and boosting 9 of 10 on correct data); the spread of PR-AUC
  across shuffles (missed most 1% leaks).

## R11. Suspicious-feature check and allow-list

- **Decision**: For each feature column, ROC-AUC on validation rows with that column as the score,
  taken as `max(auc, 1 - auc)` because direction does not matter. Any feature above
  `leakage.suspicious_auc` (default 0.95) fails unless `leakage.reviewed_features` contains an entry
  with that `feature`, a non-empty `reason`, and an ISO `reviewed` date. The check runs in `churn build`
  only when a validation partition is supplied (none exists yet, so the report records "skipped: no
  validation partition").
- **Rationale**: Clarification 2 and 3; threshold from the TRD.
- **Alternatives**: Allow-list in a separate file (rejected in clarification).

## R12. Performance

- **Decision**: One SQL query per cutoff for labels and one for features, each scanning only the
  needed window with DuckDB; join in pandas. The `events` table gets no index (columnar scans are fast
  enough at the planned sizes).
- **Rationale**: 12 cutoffs times a few seconds each is far under the 5-minute budget.
- **Alternatives**: One giant cross join of players and cutoffs (memory heavy).

## R13. Errors and exit codes

- **Decision**: Missing store file, missing or empty `events` table, or no valid cutoffs raise
  `InputError` (exit 2) with a message naming the cause and, for cutoffs, the data span and the minimum
  needed. Non-finite feature values and duplicate keys also raise `InputError` naming the feature (or
  the key) and the row count. No gate exit code is used here.
- **Rationale**: Spec edge cases and FR-012, FR-013, FR-020; consistent with feature 001.

## R14. Simulated data labeling

- **Decision**: The build copies `data_origin` from `quality_report.json` into `feature_report.json`; a
  simulated run prints a SIMULATED banner.
- **Rationale**: Principle III.
