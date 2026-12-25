# Feature Specification: Time-Ordered Splits and Held-Out Players

**Feature Branch**: `003-time-ordered-splits`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Time-ordered splits for Player Churn Prediction (PRD splitting requirement; TRD splits section; constitution Principle IV). From the `features` table built by feature 002, assign every (player, cutoff) row to train, validation or test by cutoff date, in time order, with a gap of at least the churn horizon (14 days, from config) between splits so no outcome window overlaps the next split; no row in two splits; random splits forbidden. A fixed 20% of players, chosen by a seeded keyed hash of player_hash, are held out of train and validation entirely and reported as a separate held-out-player test group. Split boundaries and the held-out share come from config. Writes a `splits` table (player_hash, cutoff, split) and a split report (rows, players and churn rate per split, boundary dates, gap check). Checks: gap respected, no overlap, held-out players never appear in train or validation, every row assigned exactly once, each split non-empty with both classes. Provides helpers that return the train/validation/test frames for later model features, and fits the feature-002 Imputer on training rows only. Out of scope: models, evaluation metrics, bootstrap intervals."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Assign every row to a time-ordered split (Priority: P1)

The builder divides the feature table into training, validation and test periods by cutoff date, with
a gap between periods, so every model is tuned on the past and judged on a later period it never saw,
the way it would be used in practice.

**Why this priority**: Random or overlapping splits let a player's future leak into training and
overstate every result. Every model in the project depends on these splits.

**Independent Test**: Split a small table whose cutoffs and expected assignments are worked out on
paper; confirm each row lands in the expected split and the cutoffs between splits are dropped.

**Acceptance Scenarios**:

1. **Given** 12 weekly cutoffs and defaults (2 test cutoffs, 2 validation cutoffs, 14-day gap),
   **When** splits are built, **Then** the latest 2 cutoffs are test, the 2 before the gap are
   validation, the earliest remaining cutoffs are train, and the one cutoff between each pair of
   splits is dropped.
2. **Given** a cutoff less than 14 days after the last cutoff of an earlier split, **When** splits are
   built, **Then** that cutoff belongs to no split and is listed as dropped in the report.
3. **Given** a cutoff exactly 14 days after the last cutoff of an earlier split, **When** splits are
   built, **Then** it is kept.
4. **Given** too few cutoffs to give the minimum validation and test cutoffs, the gaps, and at least
   one training cutoff, **When** splits are built, **Then** the run stops with a message giving the
   number of cutoffs available and the number needed.
5. **Given** the gap or the number of validation or test cutoffs is changed in configuration, **When**
   splits are rebuilt, **Then** the assignment follows the new values with no code edit.

---

### User Story 2 - Hold out a fixed group of players (Priority: P1)

A fixed share of players is never seen in training or validation, so the project can also report how
the model does on players it has never met.

**Why this priority**: A model can do well by memorising individual players. The held-out result is
the evidence that it generalises to new players.

**Independent Test**: Build splits twice with the same seed and confirm the same players are held
out; confirm none of them has a train or validation row.

**Acceptance Scenarios**:

1. **Given** the held-out share is 20% and a seed in configuration, **When** splits are built,
   **Then** about 20% of players are held out, chosen by a keyed hash of the player identifier and
   the seed, and the same players are chosen on every run.
2. **Given** a held-out player, **When** splits are built, **Then** none of that player's rows is in
   train or validation; rows in the test period form the held-out test group, and rows in earlier
   periods are dropped and counted.
3. **Given** a player who is not held out, **When** test rows are built, **Then** that player's test
   rows form the main test group, reported apart from the held-out group.
4. **Given** the same configuration and data, **When** splits are rebuilt, **Then** every row gets
   the same split.

---

### User Story 3 - Check the splits and hand them to models (Priority: P1)

The builder checks that the splits obey every rule, writes them down with a report, and gives later
steps a single way to fetch training, validation and test rows with imputation fitted on training
rows only.

**Why this priority**: The constitution requires that all models see the same splits and that every
statistic a model uses is learned from training rows only.

**Independent Test**: Corrupt a split assignment on purpose (a row in two splits, a held-out player
in training, a gap too small) and confirm each check stops the run with a clear message.

**Acceptance Scenarios**:

1. **Given** splits are built, **When** the checks run, **Then** they confirm every kept row is in
   exactly one split, the gap holds between every pair of consecutive splits, no held-out player is
   in train or validation, and train, validation and both test groups each contain churned and
   non-churned rows.
2. **Given** any check fails, **When** the run finishes, **Then** it stops with an input error naming
   the check and the count of offending rows, and writes no split table or report.
3. **Given** splits are built, **When** the report is written, **Then** it gives, per split and test
   group, the cutoff dates, rows, players and churn rate, the dropped cutoffs, the number of dropped
   held-out rows, and the result of each check, and marks simulated data as simulated.
4. **Given** a later step asks for training, validation or test rows, **When** it fetches them,
   **Then** it gets the same rows, columns and column order every time, with missing values filled
   by medians fitted on training rows only.

---

### Edge Cases

- A cutoff with no rows (no active players): it still counts as a cutoff for the time order and the
  gap; its split is simply empty of rows from that date.
- A split that ends up with only one class (all churned or none churned): the run stops, because no
  model can be tuned or judged on it.

- A held-out share that leaves no players for training: rejected as an impossible configuration.
- The feature table is missing or empty: the run stops and says to run the feature build first.
- The feature table is older than the configuration (built with a different horizon or windows): the
  run stops and says to rebuild features.
- Rebuilding splits replaces the previous split table and report entirely.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST assign splits by cutoff date only, in time order: the latest cutoffs to
  test, the cutoffs before them to validation, the earliest to train. Random assignment of rows or
  players to train, validation or test is forbidden.
- **FR-002**: System MUST give test and validation exactly the number of cutoffs set in
  configuration (default 2 each, minimum 2 each) and all remaining kept cutoffs to train.
- **FR-003**: System MUST drop every cutoff that falls less than the configured gap (default 14 days,
  at least 14 days and at least the churn horizon) after the last cutoff of the preceding split, and list it in the
  report.
- **FR-004**: System MUST stop with a message giving the cutoffs available and needed when there are
  too few cutoffs for the configured splits and gaps plus at least one training cutoff.
- **FR-005**: System MUST hold out a fixed share of players (default 20%) chosen by a keyed hash of
  the player identifier with a configured seed, so the same players are chosen on every run.
- **FR-006**: System MUST keep held-out players out of train and validation entirely; their rows in
  the test period MUST form a separate held-out test group, and their earlier rows MUST be dropped
  and counted.
- **FR-007**: System MUST report the main test group (players not held out) and the held-out test
  group separately.
- **FR-008**: System MUST assign every kept row to exactly one split and record, for each row, its
  player, cutoff and split (train, validation, test or held-out test).
- **FR-009**: System MUST check after building that: each row has one split; the gap holds between
  consecutive splits; no held-out player appears in train or validation; train, validation and each
  test group contain both churned and non-churned rows. A failed check MUST stop the run with an
  input error naming the check and the count of offending rows.
- **FR-010**: System MUST write a split report with, per split and test group, the cutoff dates,
  rows, players and churn rate, plus dropped cutoffs, dropped held-out rows, the configuration used,
  each check's result, and whether the data is real or simulated.
- **FR-011**: System MUST provide one way for later steps to fetch training, validation and test rows
  with the shared feature columns in their fixed order, so every model sees identical rows.
- **FR-012**: System MUST fit imputation statistics on training rows only and apply them unchanged to
  validation and both test groups.
- **FR-013**: System MUST read the gap, the validation and test cutoff counts, the held-out share and
  the seed from configuration, and MUST reject impossible values (gap below 14 days or below the churn horizon, fewer
  than 2 validation or test cutoffs, held-out share not above 0 or above 0.5) before any work.
- **FR-014**: System MUST stop with an input error if the feature table is missing, empty, or was
  built with different windows or horizon than the current configuration.
- **FR-015**: System MUST produce identical split assignments and reports from identical inputs and
  configuration, and MUST log row counts in and out of each step.

### Key Entities

- **Split**: one of train, validation, test (main group) or held-out test; a set of whole cutoffs.
- **Split assignment**: one row per kept (player, cutoff), naming its split.
- **Dropped cutoff**: a cutoff inside a gap; it belongs to no split.
- **Held-out player list**: the fixed players excluded from train and validation.
- **Split report**: counts, churn rates, dates, dropped items and check results for one build.
- **Model inputs**: training, validation and test rows with imputation fitted on training rows.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a hand-worked table of 12 weekly cutoffs, 100% of rows land in the split worked out
  on paper, and exactly the 2 in-gap cutoffs are dropped.
- **SC-002**: 0 rows appear in two splits, and 0 held-out players appear in train or validation, in
  every build.
- **SC-003**: The held-out share is within 2 percentage points of the configured share on the default
  simulated data, and the same players are held out on every run with the same seed.
- **SC-004**: Each deliberately broken assignment (row in two splits, held-out player in train, gap
  too small, one-class split) stops the run with a message naming the failed check.
- **SC-005**: Changing the gap or the number of validation or test cutoffs in configuration changes
  the assignment with no code edit, shown by a test.
- **SC-006**: Two builds with the same inputs and configuration give identical assignments and
  reports.
- **SC-007**: Rows fetched for models contain no missing value, and the imputation values equal
  medians computed from training rows alone.
- **SC-008**: Splitting the default simulated dataset (about 112,000 rows) completes in under 1
  minute on a laptop.

## Assumptions

- The input is the `features` table and feature report from feature 002; splits never read events.
- "At least 2" validation and test cutoffs in the TRD is read as a configured count, default exactly
  2 each; all other kept cutoffs go to train. With the default 12 cutoffs this gives 6 train, 2
  validation, 2 test and 2 dropped.
- The TRD rule is followed verbatim: a cutoff strictly less than 14 days after the last cutoff of a
  split is dropped; one exactly 14 days later is kept, so the earlier split's outcome window ends
  where the next split's first cutoff begins.
- Held-out players are chosen once, from all players in the feature table, by a keyed hash of the
  already-anonymised player identifier and the first config seed; the share is approximate because
  hashing does not give an exact count.
- The headline result (later features) uses the main test group; the held-out result is reported
  beside it.
- Feature 002's imputer is reused; scaling statistics, if a model needs them, are the model feature's
  concern and must also be fitted on training rows.
- Models, thresholds, calibration, evaluation metrics and bootstrap intervals are out of scope.
