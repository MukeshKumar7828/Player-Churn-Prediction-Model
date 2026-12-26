# Feature Specification: Documentation and Release

**Feature Branch**: `005-docs-and-release`

**Created**: 2026-12-25

**Status**: Draft

**Input**: User description: "README and model card for Player Churn Prediction (PRD FR-17
documentation, constitution deliverables): README with problem, base rate, baseline, best model with
intervals, limits; MODEL_CARD.md; DATA.md; every number traces to reports/; test_docs.py and
fresh-clone test"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Publish the leakage results (Priority: P1)

The owner runs the pipeline and the leakage checks run on the project's own data, with their results
saved in the reports, so the README can state them.

**Why this priority**: The constitution forbids publishing any result before the leakage checks
pass, and today two of them run only in automated tests.

**Independent Test**: Run the pipeline on the small data; the reports hold the shuffled-label result
and the single-feature result, and a deliberately leaky feature stops the run.

**Acceptance Scenarios**:

1. **Given** splits exist, **When** the checks run, **Then** the shuffled-label check (at least 50
   shuffles) and the single-feature check run on training and validation rows only and are saved.
2. **Given** a check fails, **When** the pipeline runs, **Then** it stops before evaluation and names
   the check.

---

### User Story 2 - Read the project in five minutes (Priority: P2)

A recruiter or interviewer opens the repository and learns the problem, what was measured, how good
the result is compared with a simple rule, and what it cannot be trusted for.

**Why this priority**: It is the artifact the application is judged on.

**Independent Test**: A reader can answer from the README alone: what is predicted, the base rate,
the simple rule's score, the best model's score with its interval, and three limits.

**Acceptance Scenarios**:

1. **Given** the reports, **When** the README is opened, **Then** its first screen says the data is
   simulated and shows base rate, recency rule and best model with intervals.
2. **Given** two models with no clear difference, **When** the README compares them, **Then** it says
   "no clear difference".
3. **Given** the model card and data record, **When** they are read, **Then** intended use,
   forbidden use, data origin, sampling bias and limits are all stated.

---

### User Story 3 - Trust that the documents are true and reproducible (Priority: P3)

The owner changes a report or a document and an automated check fails if they disagree. A fresh copy
of the repository reproduces the numbers by following the README.

**Why this priority**: It protects the claims; the documents can be written first.

**Independent Test**: Alter one number in the README and the check fails; follow the README in an
empty folder and the results match.

**Acceptance Scenarios**:

1. **Given** a README number that differs from the reports, **When** the checks run, **Then** they
   fail and name the number.
2. **Given** a new clone, **When** the README commands are followed, **Then** the results match the
   committed ones (the neural network within 0.001).

### Edge Cases

- A report file is missing: the documentation check fails and names it; it never passes by default.
- A number in a document that is a setting, not a result (for example 14 days), is matched against
  the configuration.
- The reports were produced from different code than the committed one: they are regenerated before
  release.
- The network is switched off: the documents say it was not built.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The pipeline MUST run the shuffled-label check (at least 50 shuffles, config seed) and
  the single-feature ROC-AUC check on the project data, using training and validation rows only,
  save both results in the reports, and stop before evaluation when either fails.
- **FR-002**: The README MUST state: the problem, the definition of churn, that the data is
  simulated, the base rate, the recency rule, every model's test score with its interval, the
  held-out result, the leakage results, limits, and the commands to reproduce.
- **FR-003**: The README MUST name as best the model with the best validation score, and MUST say
  "no clear difference" wherever the paired interval includes zero.
- **FR-004**: The limits section MUST state at least: results describe the simulator, not real
  players; the top of the ranking is unrealistically easy; two test cutoffs only; intervals cover
  player sampling only; segments, ablations and error analysis were not done; predictions are not
  causes.
- **FR-005**: MODEL_CARD.md MUST state intended use, what the model must not be used for, training
  and test data, metrics with intervals, and limits.
- **FR-006**: DATA.md MUST be completed: source (the project's simulator), licence, dates covered,
  sampling method, known bias, and "simulated".
- **FR-007**: An automated check MUST fail when a result number in the README or model card does not
  match the reports, when a required section is missing, or when "simulated" is absent.
- **FR-008**: A fresh clone MUST reproduce the reported metrics by following the README, in at most
  three commands after cloning; the comparison and its result MUST be recorded.
- **FR-009**: The committed reports and figures MUST come from one full run of the committed code.
- **FR-010**: No document may contain personal data, raw data or secrets, or claim anything about a
  real game or company.

### Key Entities

- **Claim**: a number or statement in a document, with the report file it comes from.
- **Leakage result**: check name, pass or fail, and the measured values.

## Success Criteria *(mandatory)*

- **SC-001**: 100% of result numbers in the README and model card match the reports.
- **SC-002**: A reader can find base rate, simple rule, best model, interval and limits in under 5
  minutes.
- **SC-003**: A fresh clone reaches matching results in under 45 minutes using only the README.
- **SC-004**: Every constitution deliverable (README, DATA.md, MODEL_CARD.md, reports) exists and
  every Must requirement of the PRD is passed or listed as not met.

## Assumptions

- Features 001 to 004 are committed before the final numbers are produced.
- The data stays simulated; no real data source is added.
- Segments, ablations, permutation importance and error analysis (PRD FR-14, FR-15) are not built and
  are listed as limits.
- Resume bullets and the application itself are written by the owner, outside this repository.
- Repository visibility is the owner's decision. It is private now, so reviewers cannot open the
  link until it is made public or they are invited.
- Target date 2026-12-28; hard deadline 2027-01-04.
