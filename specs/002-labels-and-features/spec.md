# Feature Specification: Churn Labels and Leakage-Free Features

**Feature Branch**: `002-labels-and-features`

**Created**: 2026-11-12

**Status**: Draft

**Input**: User description: "Churn labels and leakage-free features for Player Churn Prediction (PRD FR-3, FR-4; TRD sections 2 and 4; build order steps 4 and 5). From the cleaned events store produced by feature 001, build the feature table with one row per active player per weekly cutoff: the churn label (1 if no events in [t, t+14d), rows only for players with an event in [t-28d, t)), first and last valid cutoff rules, edge cases (event at t belongs to the label window, event at t+14d counts as churned, single-event players flagged low_history), and the feature set (recency, frequency, trend, engagement shape, experience, tenure, flags) computed only from events strictly before the cutoff, with imputation medians fit on training rows only and a single fixed feature column order. Includes the leakage tests: future-event mutation (features identical) with its sensitivity check, label isolation, shuffled-label check, and the suspicious-feature check (any feature with validation ROC-AUC above 0.95 fails the run until reviewed). Windows and horizon come from config so changing horizon 14 to 7 needs no code edit. Out of scope: splits, models, evaluation."

## Clarifications

### Session 2026-11-12

- Q: Should the shuffled-label and suspicious-feature checks be built in this feature as reusable checks tested on simulated data, or moved to the modeling feature? → A: Build both here as reusable checks that take a partition and a scorer, tested with a simple time-ordered partition and scorer on simulated data; the modeling feature wires in the real model.
- Q: Where should a person's decision that a flagged suspicious feature is legitimate be recorded? → A: In an allow-list in the configuration file (feature name, reason, date reviewed); the check passes only for features listed there.
- Q: Should the leakage checks run on every real feature build, or only as automated tests on the fixture? → A: Every build runs the checks that need no extra data copies (unique-key check, non-finite check, and the suspicious-feature check when a validation partition is supplied); the mutation, sensitivity, label-isolation and shuffled-label checks run as automated tests on the fixture.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Build the churn label and the eligible player rows (Priority: P1)

The builder turns the cleaned events into a table with one row per active player per weekly
cutoff, each carrying a churn label, so every later step trains and evaluates on the same,
correctly defined rows.

**Why this priority**: The label and the choice of rows are the foundation of the project. A wrong
boundary here silently corrupts every number that follows.

**Independent Test**: Build labels from a tiny hand-made event log whose answers are worked out on
paper, covering every boundary day. Delivers a verified label table on its own.

**Acceptance Scenarios**:

1. **Given** a player with an event exactly 28 days before a cutoff, **When** rows are built,
   **Then** the player is active at that cutoff; a player whose latest event is 29 days before is
   not, and gets no row.
2. **Given** a player with an event exactly at the cutoff and none other in the following 14 days,
   **When** the label is built, **Then** the event counts toward the label window and the player is
   not churned.
3. **Given** a player with an event 13 days after the cutoff, **When** labeled, **Then** the label
   is 0 (not churned).
4. **Given** a player whose next event is exactly 14 days after the cutoff, **When** labeled,
   **Then** the label is 1 (churned), because the outcome window does not include that moment.
5. **Given** a player whose first event is at or after the cutoff, **When** rows are built,
   **Then** that player has no row for that cutoff.
6. **Given** data that starts on day 0 and ends on day N, **When** cutoffs are chosen, **Then** the
   first cutoff is at least 28 days after the data start, and the last is early enough that its full
   14-day outcome window lies inside the data.
7. **Given** the churn horizon is changed from 14 to 7 or 30 days in the configuration, **When**
   rows are rebuilt, **Then** labels and the last valid cutoff change accordingly with no code edit.

---

### User Story 2 - Compute features that cannot see the future (Priority: P1)

For every row, the builder gets a fixed set of features that describe the player's recent behavior
using only events strictly before the cutoff, in one fixed column order that every model will share.

**Why this priority**: Features are the model's only inputs; any use of information from the outcome
window would make results look better than they are.

**Independent Test**: Compute every feature by hand on a tiny event log and compare with the table;
then change any event at or after the cutoff and confirm no feature value changes.

**Acceptance Scenarios**:

1. **Given** a tiny event log, **When** features are built, **Then** each feature equals its
   hand-computed value, including players with one event, a long gap, or a first event at the data
   start.
2. **Given** a feature table for a cutoff, **When** any event at or after that cutoff is deleted,
   duplicated or moved later in time, **Then** every feature in the rebuilt table is identical.
3. **Given** a player with one event in the 28-day window, **When** features are built, **Then**
   the player is kept and flagged as having low history, and gap and trend features are defined
   without error.
4. **Given** missing durations or outcomes for some events, **When** features are built, **Then**
   a missing-value indicator is recorded and no feature is left empty after imputation.
5. **Given** imputation statistics, **When** they are computed, **Then** they come only from rows
   designated as training rows and are applied unchanged to all other rows.
6. **Given** any model asks for the features, **When** it reads the table, **Then** the columns are
   always the same list in the same order.

---

### User Story 3 - Prove the pipeline has no leakage (Priority: P1)

The builder runs leakage checks that fail loudly if features can see the future, if labels depend on
anything but the outcome window, or if a feature looks too good to be true.

**Why this priority**: The PRD calls leakage the top risk; these checks are the evidence that the
project's results can be trusted, and they block any published result when they fail.

**Independent Test**: Run each check on the synthetic data; confirm each passes on correct data and
fails on a deliberately leaky variant.

**Acceptance Scenarios**:

1. **Given** the mutation described in Story 2, **When** the future-event check runs, **Then** it
   passes only if the two feature tables are exactly equal.
2. **Given** events before the cutoff are changed, **When** the sensitivity check runs, **Then** at
   least one feature changes; a check that cannot fail is reported as broken.
3. **Given** events before the cutoff are changed in ways that leave the outcome window untouched,
   **When** the label-isolation check runs, **Then** all labels are identical.
4. **Given** training labels are randomly shuffled at least 50 times, **When** the shuffled-label
   check runs, **Then** it passes only if the 95% interval of the mean validation area under the ROC
   curve contains 0.5; a mean that stays away from 0.5 fails the check.
5. **Given** any single feature that separates churners from non-churners with area under the ROC
   curve above 0.95 on validation rows, **When** the suspicious-feature check runs, **Then** the run
   fails until a person lists that feature, with a reason and review date, in the reviewed allow-list in the configuration.
6. **Given** a feature table, **When** the build finishes, **Then** a non-finite value in any
   feature stops the run and names the feature and the number of affected rows.

---

### Edge Cases

- A cutoff with no active players: no rows, reported in the row-count log, not an error.
- No valid cutoffs (data span too short): the build stops with a message giving the data span and
  the minimum needed.
- Several events at the same timestamp: all count toward frequency features; the same instant is one
  event day.
- Event exactly at a window boundary (t - 7, t - 14, t - 28 days): included in the window that
  starts at that moment, excluded from windows that end there.
- Weekend share uses UTC calendar days.
- A player's first event ever seen is at the data start: tenure is flagged as censored (it measures
  time observed, not account age).
- Optional fields (duration, outcome) present for fewer than 95% of events: their features do not
  exist, and the report says so.
- Players with very long gaps or all events on one day: features defined, no divide-by-zero.
- The event store from feature 001 is empty or missing: the build stops with an input error.
- Changing window lengths in the configuration to impossible values (zero, negative): rejected before
  any work, as in feature 001.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST build one row per (player, weekly cutoff) for every player active at that
  cutoff, where active means at least one event in the 28 days before the cutoff, with the window
  length read from configuration.
- **FR-002**: System MUST label each row 1 if the player has no event in the half-open window from
  the cutoff up to but not including the cutoff plus the churn horizon, otherwise 0.
- **FR-003**: System MUST give an event exactly at the cutoff to the outcome window and never to the
  feature window, and MUST treat an event exactly one horizon after the cutoff as outside the window.
- **FR-004**: System MUST choose cutoffs so the first is at least one activity window after the data
  start and the last leaves a complete outcome window inside the data, using the same schedule as the
  data gate.
- **FR-005**: System MUST NOT create a row for a player whose first event is at or after the cutoff.
- **FR-006**: System MUST compute every feature only from events strictly before the cutoff, in a
  single place that the leakage tests target.
- **FR-007**: System MUST provide these feature groups with the definitions in the project technical
  document: recency (days since last event; days since first event in the window), frequency (events
  in the last 7, 14 and 28 days; distinct active days in 28), trend (recent rate versus previous
  rate; longest gap), engagement shape (mean duration; weekend share), experience (win rate), tenure
  (days since first event ever seen), and flags (low history, duration missing, outcome missing,
  tenure censored).
- **FR-008**: System MUST define every feature for every row, including players with one event, with
  stated values for edge cases (zero events in a short window, single event, no durations).
- **FR-009**: System MUST include duration-based and outcome-based features only if the optional field
  is present for at least 95% of events, and MUST say in the report when they are dropped.
- **FR-010**: System MUST fit imputation statistics only on rows designated as training rows and apply
  them unchanged elsewhere, and MUST leave no empty value in any feature after imputation.
- **FR-011**: System MUST keep the feature list and its order in one shared definition used by every
  consumer.
- **FR-012**: System MUST make (player, cutoff) unique and enforce it with a check.
- **FR-013**: System MUST stop with the feature name and affected row count if any feature contains a
  non-finite value.
- **FR-014**: System MUST provide a future-event mutation check: deleting, duplicating or delaying all
  events at or after a cutoff leaves every feature identical.
- **FR-015**: System MUST provide a sensitivity check that changing events before the cutoff changes at
  least one feature, so the mutation check is known to be capable of failing.
- **FR-016**: System MUST provide a label-isolation check: changing events before the cutoff without
  touching the outcome window leaves all labels identical.
- **FR-017**: System MUST provide a shuffled-label check and a suspicious-feature check (single feature
  with validation ROC-AUC above 0.95 fails until a person lists it in the reviewed allow-list in the configuration with a reason and review date), each runnable on any
  partition of rows and any scoring function the caller supplies, and MUST be tested in this feature
  with a time-ordered partition and a simple scorer on the simulated data.
- **FR-018**: System MUST read all window lengths, the horizon and the cadence from configuration, so
  changing the horizon requires no code change.
- **FR-019**: System MUST log row counts in and out of each step, and rerunning with the same inputs and
  configuration MUST produce an identical feature table.
- **FR-020**: System MUST stop with an input error if the event store is missing or empty, and with a
  clear message if no valid cutoffs exist.
- **FR-021**: System MUST run the unique-key check and the non-finite check on every feature build, and the
  suspicious-feature check on every build that is given a validation partition; the mutation,
  sensitivity, label-isolation and shuffled-label checks MUST run as automated tests on the synthetic
  fixture.

### Key Entities

- **Cutoff**: a weekly moment in time; the point where features end and the outcome window begins.
- **Player-cutoff row**: one active player at one cutoff, with key (player, cutoff), a churn label, a
  set of features, and flags.
- **Feature table**: all player-cutoff rows, with a fixed ordered list of feature columns.
- **Feature definition list**: the single ordered list of feature names and meanings shared by every
  consumer.
- **Imputation statistics**: median values computed on training rows only, applied everywhere.
- **Reviewed allow-list**: configuration entries naming a feature, the reason a person judged its high
  separation legitimate, and the date reviewed; read by the suspicious-feature check.
- **Leakage check result**: pass or fail for each check, with the reason and the affected feature or
  row count.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the hand-made boundary log, 100% of label cases match their paper answers (events at
  t - 29, t - 28, t, t + 13, t + 14 days, and none).
- **SC-002**: On the hand-made feature log, every feature of every row equals its hand-computed value.
- **SC-003**: After the future-event mutation, 0 feature values differ across the whole table; after the
  pre-cutoff mutation, at least 1 feature differs.
- **SC-004**: After the label-isolation mutation, 0 labels differ.
- **SC-005**: On the synthetic data, the shuffled-label check passes for correct scorers and fails
  when validation answers are leaked into training, and a deliberately leaky feature is caught by the
  suspicious-feature check.
- **SC-006**: Changing the horizon from 14 to 7 days in the configuration changes the labels and the
  last valid cutoff with no code edit, shown by a test.
- **SC-007**: (player, cutoff) is unique in 100% of tables built, and no feature value is empty or
  non-finite after imputation.
- **SC-008**: Two builds with the same inputs and configuration give identical tables.
- **SC-009**: A feature build on the default simulated dataset (about 15,000 players, 120 days)
  completes in under 5 minutes on a laptop.

## Assumptions

- The cleaned event store from feature 001 is the only input; its player identifiers are already
  anonymised and its times are in UTC.
- Cutoffs use the same weekly schedule and window definitions as the data gate, so the two features
  never disagree about which cutoffs exist.
- Splits do not exist yet. "Training rows" is a selection the caller passes in; this feature provides the
  imputation and the checks, and the splitting feature later supplies the real training, validation and
  test rows.
- The shuffled-label and suspicious-feature checks need a scoring function and a train/validation
  partition. This feature delivers them as reusable checks that accept both, tested here with a simple
  time-ordered partition and a simple scorer that fits on the training labels, on the synthetic data; wiring them to the gradient-boosting
  model happens in the modeling feature.
- The shuffled-label check uses the spread across shuffles for its interval (research.md R10); the
  player-level bootstrap is left to the evaluation feature.
- Feature definitions, windows (7, 14, 28 days) and edge-case values follow the project technical
  document verbatim, as Principle II of the constitution requires.
- Tenure is censored at the data start and reported as time observed, not account age.
- Models, splits, evaluation, reports and the dashboard are out of scope for this feature.
