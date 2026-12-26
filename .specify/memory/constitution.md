<!--
Sync Impact Report
Version change: (unratified template) → 1.0.0 → 1.0.1 (2026-11-12: Principle I clarified so the
  data gate may count events without building model inputs; PATCH)
  → 1.0.2 (2026-11-12: shuffled-label check worded as the base rate lying inside the shuffled
  model's PR-AUC bootstrap interval, matching the PRD; PATCH)
  → 2.0.0 (2026-11-30: shuffled-label check redefined as the mean validation ROC-AUC over at
  least 50 shuffles being consistent with 0.5; MAJOR because a leakage criterion is redefined.
  Reason: measured on correct simulated data, the single-shuffle rule rejected logistic
  regression in 8 of 10 runs and gradient boosting in 9 of 10. Departs from the PRD success
  metric "PR-AUC falls to the base rate"; mean PR-AUC stays above the base rate on clean runs.
  Evidence: specs/002-labels-and-features/research.md R10)
  → 3.0.0 (2026-12-25: random labels are balanced and scored in flipped pairs, with a 0.005
  tolerance; MAJOR because a criterion changes after data was analyzed. Reason: on a real dataset
  with churn rate 0.59 the old rule failed below chance, and its result followed the label rate.
  It also raised chance failures on clean data. No real-data model score had been seen.
  Evidence: specs/002-labels-and-features/research.md R10)
Modified principles: none (all principle slots newly defined)
Added sections: Core Principles I–VII, Data, Technology & Constraints, Development Workflow &
  Quality Gates, Governance
Removed sections: none
Deferred TODOs:
  - TODO(DATA_SOURCE): data source and licence are undecided; decide by 2026-11-22 (PRD gate).
  - TODO(DEPENDENCY_LOCK): pin library versions in a lock file at skeleton setup (TRD step 1).
  - TODO(REPO_VISIBILITY): decide public vs private until data terms are confirmed (PRD open question).
Sources: Player Churn Prediction PRD.docx and TRD.docx (dated 2026-11-11).
Note: separate from the SLA Sentinel constitution in C:\Users\Mukes\projects\.specify.
-->
# Player Churn Prediction Constitution

## Core Principles

### I. Leakage-Free by Construction (NON-NEGOTIABLE)
Every feature for cutoff t MUST use only events with event_time < t. Only the feature SQL reads
events to build model inputs (the data gate MAY also read events, solely to count active and
churned players per cutoff with the project definitions, and MUST NOT pass any per-player value
to a model step), and it MUST apply that filter in one function that the mutation test targets. No feature
MAY use activity in [t, t + horizon), directly or through whole-table aggregates. Imputation
medians and scaling statistics MUST be fit on training rows only. The leakage tests MUST pass
before any result is published: future-event mutation (features identical), its sensitivity
check (pre-cutoff mutation changes at least one feature), label isolation, and the shuffled-label
check (over at least 50 random labellings of the training rows, half ones and half zeros, each
paired with its flip and drawn from a config seed, the 95% t-interval of the pair-mean validation
ROC-AUC comes within 0.005 of 0.5; the mean PR-AUC and base rate are reported beside it; the seed and shuffle count MUST NOT be changed after a result is seen in
order to pass). Any single feature with
validation ROC-AUC above 0.95 MUST fail the run until a person reviews and records why it is
allowed.
Rationale: a churn project can look excellent because of a bug; leakage control is the
demonstration.

### II. Definitions Are the Single Source of Truth
The TRD definitions (cutoff, active player, feature window, churn label, first and last valid
cutoff, edge cases) MUST be used verbatim by code, tests and README. Windows, horizon, cadence,
thresholds and seeds MUST come from one config.yaml; unknown keys or impossible windows MUST
stop the run before any work. Changing the horizon from 14 to 7 or 30 days MUST need no code
edit. Boundary cases (event at t, at t + 13d, at t + 14d, at t - 28d, at t - 29d) MUST be tested
before label code is written.
Rationale: one definition prevents silent drift between code, tests and claims.

### III. Honest Claims, Intervals and Baselines
Every model result MUST appear beside the base rate and the recency-rule baseline, with a 95%
player-level bootstrap interval (1,000 resamples, fixed seed; players resampled with all their
rows). A model is "better" only when a paired bootstrap interval for the difference excludes
zero; otherwise report "no clear difference". Results MUST be described as prediction, never
cause. Simulated results MUST be labeled "simulated" everywhere they appear. Segments under 500
rows MUST be flagged with no conclusion drawn. A small gain, or none, over a strong baseline is
a valid, reportable result. Every number in the README and on the resume MUST trace to a file in
reports/.
Rationale: the project is judged on rigor and honesty, not on score.

### IV. Fair, Time-Ordered Comparison
All four models (recency rule, logistic regression, gradient boosting, MLP) MUST see the same
rows, the same feature columns in the same order, and the same splits. Splits MUST be ordered in
time with a gap of at least 14 days and no row in two splits; random splits are forbidden. A
fixed 20% of players, chosen by seeded hash, MUST be held out of train and validation and
reported separately. Hyperparameters, thresholds, early stopping and calibration MUST be chosen
on validation only; the test set is scored once per final configuration and never resampled.
Library early stopping that holds out random rows is forbidden. Each model MUST beat a constant
predictor on validation or the report flags it. Primary metric is PR-AUC; accuracy MUST NOT be
the headline.
Rationale: random splits leak a player's future into training and overstate results.

### V. Reproducibility and Pipeline Purity
A fresh clone MUST reproduce the reported metrics in three commands from the same seeds. Steps
share data only through files and tables, never in-memory state; each step is idempotent and
takes the config path. Each model module MUST expose fit(train_df, val_df, config, seed) and
predict_proba(df). Every run MUST write run.json (config, data hash, git commit, seeds, library
versions, wall-clock time). All randomness draws from config seeds; PyTorch runs CPU-only with
deterministic settings and a stated tolerance. Every step MUST log row counts in and out.
Exit codes: 0 success, 2 input or schema error, 3 data gate failed.
Rationale: reviewers and the builder must be able to rerun and explain everything.

### VI. Data Integrity, Licensing and Privacy
Defective data MUST be counted and reported, never silently kept or repaired: missing IDs,
future timestamps, unknown event types, exact duplicates, implausible durations. A source MUST
be used only if its licence allows the planned collection, storage and publication; the decision
MUST be recorded in DATA.md before any large download, and if the terms do not allow it the
source changes, not the terms. The data gate (min active players per cutoff, min cutoffs, churn
rate range, max invalid share, licence field) is fixed in config before analysis and MUST NOT be
loosened after seeing data; a failure stops the pipeline unless simulate: true. Only salted,
hashed player IDs MAY be stored (salt outside the repo); raw IDs MUST NOT be written to disk
after ingest; no names, emails or chat text. Raw data MUST NOT be committed. Sampling method,
bias, collection dates and real-versus-simulated status MUST be stated in DATA.md and the README.
Rationale: licence, privacy and sampling bias are the largest project risks.

### VII. Scope Discipline and Test-First
The PRD non-goals are the contract: no real-time serving, deployment or dashboard; no causal or
retention-effect claims; no claims about specific companies or other games; no leaderboard
chasing at the cost of rigor. Build in TRD order, writing each step's tests from the definitions
before its code; nothing later starts until earlier tests pass. The minimum viable project
(all Must requirements) MUST be shippable alone; scope is cut in the PRD order: MLP first, then
segments and ablations. The labeled simulator is used only if the data gate fails by 2026-11-22.
Rationale: a solo, time-boxed build finishes only if scope is protected.

## Data, Technology & Constraints

- Language and packaging: Python 3.11, pyproject.toml, `pip install -e .`; dependencies pinned in
  a lock file.
- Libraries: DuckDB (SQLite fallback), pandas, NumPy, scikit-learn (HistGradientBoosting),
  PyTorch (CPU), matplotlib, pytest, ruff.
- Cost and compute: $0, laptop CPU, no GPU; full pipeline on the sample dataset under 30 minutes;
  designed for 16 GB RAM (sample players, not events, if larger, and say so).
- Secrets: API keys from environment variables; `.env` git-ignored; CI holds no real keys.
- Code quality: ruff clean; type hints on public functions; each module has a docstring stating
  its single purpose.
- Portability: CI on Linux; macOS expected; Windows not guaranteed.
- Deadline: application submitted by 2026-12-28; hard backstop 2027-01-04.

## Development Workflow & Quality Gates

- CI (GitHub Actions, every push and pull request) MUST pass: ruff check and format check;
  pytest with coverage of at least 85% on labels.py, features.py, splits.py and evaluate.py;
  a smoke run `churn all --config tests/ci_config.yaml` on the synthetic fixture; CI MUST also
  fail on any tracked file over 5 MB or under data/.
- Tests use a seeded synthetic fixture (about 2,000 players, 120 days, known churn behavior) so
  CI needs no real data.
- Merge is blocked by lint, test and coverage failures; publishing any README result is blocked
  by leakage test failures; submission is blocked by a failing test_docs.py or fresh-clone test.
- All Must requirements (FR-1 to FR-8, FR-10 to FR-12, FR-16, FR-17) MUST pass their acceptance
  criteria before submission; FR-9, FR-13 to FR-15 are Should; FR-18 is conditional.
- Phase gates: a failing gate stops work at that phase (fix leakage before any modeling; drop
  the MLP before dropping the limits section).
- Deliverables: README (problem, base rate, baseline, best model with intervals, limits),
  DATA.md, MODEL_CARD.md, reports/.

## Governance

This constitution supersedes other practices for this project. Amendments MUST be written, state
the rationale, update the Sync Impact Report and version, and MUST NOT change pre-registered
gates or thresholds (Principle VI, data gate) after the affected data has been analyzed except
by a MAJOR amendment that records why.

Versioning follows semantic versioning: MAJOR for removed or redefined principles or gates, MINOR
for added principles or materially expanded guidance, PATCH for clarifications and wording.

Compliance: every spec, plan and PR MUST be checked against these principles; any deviation MUST
be justified in writing. README, model card and resume claims MUST be reviewed against Principle
III before submission.

**Version**: 3.0.0 | **Ratified**: 2026-11-12 | **Last Amended**: 2026-12-25
