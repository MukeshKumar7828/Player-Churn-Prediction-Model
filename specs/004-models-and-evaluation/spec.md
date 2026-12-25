# Feature Specification: Models and Evaluation

**Feature Branch**: `004-models-and-evaluation`

**Created**: 2026-12-24

**Status**: Draft

**Input**: User description: "Models and evaluation for Player Churn Prediction (PRD/TRD models and
evaluation requirements; constitution Principles III and IV). From load_partitions (feature 003):
baselines, logistic regression and gradient boosting, tuned and calibrated on validation only,
evaluated once on test and held-out test, with player-level bootstrap intervals, over the config
seeds, with a committed evaluation report."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Score the baselines and logistic regression (Priority: P1)

The project owner runs training and evaluation and sees the recency rule and logistic regression
scored on the test period, beside the base rate, each number with its uncertainty interval.

**Why this priority**: It is the first honest result. It can be published even if nothing else is
finished.

**Independent Test**: Run training and evaluation on the simulated data with only these two models;
the results file holds every metric with an interval, the base rate and the row and player counts.

**Acceptance Scenarios**:

1. **Given** splits exist, **When** training runs, **Then** every choice (penalty strength, alert
   threshold, calibration) is made from validation rows and predictions are saved for every split.
2. **Given** saved predictions, **When** evaluation runs, **Then** test results are reported for both
   models beside the base rate, with 95% intervals.
3. **Given** the same inputs and config, **When** both steps run again, **Then** the results are
   identical.

---

### User Story 2 - Add gradient boosting and compare fairly (Priority: P2)

The owner adds the main model and learns whether it beats logistic regression and the recency rule,
or whether there is no clear difference.

**Why this priority**: The comparison is the headline claim, and it needs Story 1's scoring.

**Independent Test**: Train the boosted model within its fixed search budget over the config seeds;
the results show its metrics, the spread across seeds, and a paired interval for its difference from
each baseline.

**Acceptance Scenarios**:

1. **Given** the fixed search space, **When** training runs, **Then** exactly the configured number
   of settings is tried per seed and the winner is chosen on validation only.
2. **Given** two models scored on the same test rows, **When** the paired interval for their
   difference includes zero, **Then** the report says "no clear difference".
3. **Given** the test period, **When** results are reported, **Then** the held-out players appear as a
   separate group, never merged with the headline result.

---

### User Story 3 - Add the neural network (Priority: P3)

The owner adds a small neural network on the same features and learns how it compares with the
other models.

**Why this priority**: The PRD rates it "Should". The first two stories must stand without it, so
it can still be cut if the date is at risk.

**Independent Test**: Train the network over the config seeds; the results show its metrics, the
spread across seeds and paired differences from the other models.

**Acceptance Scenarios**:

1. **Given** splits exist, **When** the network trains, **Then** it uses the same rows, columns and
   splits as the other models and stops by validation PR-AUC.
2. **Given** the same seed and config on the same machine, **When** it trains twice, **Then** the
   metrics differ by no more than the stated tolerance.

---

### User Story 4 - Read the report and the ranked list (Priority: P4)

A reviewer opens the committed results and figures and can tell what was measured, on what, and how
sure the numbers are. The owner can also print the ranked risk list for one cutoff.

**Why this priority**: It turns numbers into something a recruiter or interviewer can read.

**Independent Test**: Run the whole pipeline with one command on the small CI data; the report,
figures and ranked list are produced and marked "simulated".

**Acceptance Scenarios**:

1. **Given** evaluation has run, **When** the reports folder is opened, **Then** it holds one results
   table, a precision-recall figure, a calibration figure and a lift figure.
2. **Given** a chosen cutoff, **When** the ranked list is requested, **Then** players are listed by
   predicted risk with the observed churn rate in the top 10% and top 20%.
3. **Given** a fresh work folder, **When** the single end-to-end command runs, **Then** every step
   runs in order and stops at the first failure.

### Edge Cases

- A model does not beat a constant prediction on validation: the run continues and the report flags
  that model prominently.
- A bootstrap resample holds only one class: that resample is skipped and counted; if more than 1%
  are skipped, the interval is not reported.
- Fewer than 10 players in a test group: no interval is reported for that group.
- A group with fewer than 500 rows is flagged and no conclusion is drawn from it.
- Predicted scores tie at a top-10% or top-20% boundary: ties are broken in a seeded random order.
- Splits are missing or were built from different features or settings: stop and name the step to
  rerun.
- Evaluation finds predictions that do not match the current splits: stop.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST train and score a constant predictor (training base rate) as a floor,
  and four models: a recency rule (days since last event), logistic regression (standardised features,
  penalty strength from {0.01, 0.1, 1, 10}, class weights), gradient boosting and a small neural
  network (two hidden layers of 64 and 32 units, dropout 0.2).
- **FR-002**: Every model MUST receive the same rows, the same feature columns in the same order and
  the same splits, read through the single partitions entry point of feature 003. Scaling MUST be
  fitted on training rows only.
- **FR-003**: Gradient boosting MUST use a fixed random search of 30 settings (learning rate 0.03,
  0.05 or 0.1; leaf nodes 15, 31 or 63; minimum samples per leaf 20, 50 or 100; L2 penalty 0, 1 or
  10), and MUST choose its number of iterations on validation. No random row holdout is allowed.
- **FR-003a**: The neural network MUST train with a positive-class weight for at most 100 epochs,
  stopping after 10 epochs without a better validation PR-AUC, with learning rate 0.001, weight
  decay 0.0001 and batch size 512, on the processor only and with deterministic settings.
- **FR-004**: All hyperparameters, iteration counts, alert thresholds and calibration MUST be chosen
  from validation rows only, by validation PR-AUC (calibration by validation Brier score). Test and
  held-out test rows MUST NOT influence any choice, and the test set is never resampled for
  training.
- **FR-005**: Each model's scores MUST be calibrated into probabilities. The recency rule uses a
  monotonic calibration and also reports two alert thresholds (best F1 and top-10% cut).
- **FR-006**: Each trained model MUST be scored over the config seeds; the report shows the mean and
  the range across seeds, separately from the bootstrap interval.
- **FR-007**: Evaluation MUST report, for test and for held-out test separately: PR-AUC (primary),
  ROC-AUC, Brier score, a 10-bin calibration table with expected calibration error, and recall,
  precision and lift at the top 10% and 20% (computed per cutoff, then averaged over cutoffs).
- **FR-008**: Every metric MUST carry a 95% interval from 1,000 resamples of players (all of a
  player's rows together) with a fixed seed, and MUST appear beside the base rate, row count and
  player count.
- **FR-009**: Comparisons between models MUST use paired resamples. A model is called better only
  when the interval of the difference excludes zero; otherwise "no clear difference".
- **FR-010**: The test set MUST be scored once per final configuration: evaluation reads saved
  predictions and never retrains or retunes.
- **FR-011**: The system MUST save predictions (player code, cutoff, split, label, raw score,
  probability) per model and seed, keep them out of version control, and record a fingerprint that
  ties them to the splits and settings that produced them.
- **FR-012**: The system MUST write a committed results table and precision-recall, calibration and
  lift figures, all marked "simulated" when the data is simulated, containing aggregates only.
- **FR-013**: The system MUST print the ranked risk list for a chosen cutoff, using player codes
  only, with the observed churn rate in the top 10% and 20%.
- **FR-014**: A single command MUST run ingest, build, split, train and evaluate in order, and the
  automated checks MUST run it on the small CI data.
- **FR-015**: Search size, penalty values, network settings, top shares, bootstrap count, bin count and seeds MUST
  come from the single config file; impossible values MUST stop the run before any work.
- **FR-016**: Every command MUST write a run record, log row counts, stop with the existing error
  codes and give identical results for identical inputs and config (the neural network: within a
  stated tolerance of 0.001 on each metric).
- **FR-017**: Report text MUST describe prediction only, never cause.

### Key Entities

- **Model run**: one predictor and seed, with its chosen settings, calibration and validation score.
- **Prediction**: one (player code, cutoff) row with split, true label, raw score and probability.
- **Result**: one (model, group, metric) value with interval, spread across seeds, rows and players.
- **Comparison**: the difference between two models on one metric and group, with its paired
  interval and verdict.

## Success Criteria *(mandatory)*

- **SC-001**: On the default data, one command goes from raw events to the results table in under
  30 minutes on a laptop CPU.
- **SC-002**: Every metric in the results table has an interval, base rate, row count and player
  count, or a stated reason why not.
- **SC-003**: Changing any test or held-out label changes no chosen setting, threshold, calibration
  or prediction.
- **SC-004**: Two runs with the same inputs and config give identical results tables, except the neural
  network's metrics, which agree within 0.001.
- **SC-005**: Metrics on a hand-worked example match the paper answers, and a player's rows always
  move together in resampling.
- **SC-006**: Every trained model beats the constant predictor on validation PR-AUC on the default
  data, or the report flags it.

## Assumptions

- The neural network (PRD FR-9, "Should") is included at the owner's choice. It is built after the
  other models, and is still the first item cut if the 2026-12-28 date is at risk. The optional
  sequence model is left out.
- Out of scope: segments, ablations, permutation importance, error analysis (PRD FR-14, FR-15), and
  the README, model card and documentation test (FR-17), which follow in the next feature.
- Calibration method (isotonic or sigmoid) is picked by Brier score on validation players the
  calibrator was not fitted on, using player-level folds inside validation, then refitted on all
  validation rows.
- Validation is used for several choices, so validation scores are optimistic; only test and
  held-out test are reported as results.
- Intervals cover sampling of players, not differences between time periods; with two test cutoffs
  the report says so.
- All current results come from the labeled simulator and describe the simulator, not real players.
