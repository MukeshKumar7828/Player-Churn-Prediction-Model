# Implementation Plan: Churn Labels and Leakage-Free Features

**Branch**: `002-labels-and-features` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-labels-and-features/spec.md`

## Summary

Add `churn build`: from the cleaned `events` table of feature 001 it builds one row per active
player per weekly cutoff with the churn label and a fixed, ordered set of features computed only
from events strictly before the cutoff, writes a `features` table and a feature report, and runs the
per-build checks (unique key, non-finite values, suspicious feature when a validation partition is
given). Imputation and the four fixture-based leakage checks (future-event mutation with its
sensitivity check, label isolation, shuffled labels) are reusable functions tested on the simulated
data. The cutoff schedule and window boundaries move into one shared module used by the gate and the
new code. Decisions and rejected alternatives are in [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11

**Primary Dependencies**: DuckDB, pandas, NumPy, PyYAML (existing); scikit-learn and SciPy added for ROC-AUC,
average precision and t-intervals (needed by the leakage checks, and by the modeling feature later).

**Storage**: Same DuckDB file as feature 001 (`data/work/events.duckdb`); new table `features`;
JSON report `reports/feature_report.json`.

**Testing**: pytest on hand-made tiny logs with paper-worked answers (written before the code) and the
seeded simulator for the leakage checks; coverage held at or above 85% (constitution gate covers
`labels.py` and `features.py`).

**Target Platform**: Laptop CPU; Linux CI; Windows developer machine.

**Project Type**: Single Python package, extends the `churn` command line.

**Performance Goals**: Build on the default simulated dataset (about 15,000 players, 12 cutoffs) in
under 5 minutes (SC-009); expected well under 1 minute.

**Constraints**: 16 GB RAM; every step reads and writes files and tables only; deterministic output;
no network; $0.

**Scale/Scope**: up to about 10^5 active player-cutoff rows per cutoff and about 10^7 events; one
feature table per run.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Leakage-free | Features come from one SQL relation `history_before(cutoff)` that applies `event_time < cutoff`; nothing else feeds model inputs. Labels read the outcome window to build the target, not model inputs (constitution 2.0.0 wording). Mutation, sensitivity, label-isolation, shuffled-label and suspicious-feature checks are all delivered. Imputation fit on caller-designated training rows only. | Pass |
| II. Definitions are the source of truth | Windows, horizon and cadence come from config; cutoff schedule and window boundaries live in one shared module used by gate, labels and features; boundary cases are tested before code. | Pass |
| III. Honest claims | Report states `data_origin` (simulated runs labeled "simulated"), base rate, and which checks ran or were skipped. | Pass |
| IV. Fair comparison | Single shared feature list and order for all consumers (`feature_columns`). No splits yet; partitions are supplied by the caller. | Pass |
| V. Reproducibility and purity | Files in and out, idempotent rebuild of the `features` table, sorted rows, row counts logged, exit codes 0 and 2. | Pass |
| VI. Data integrity, licensing, privacy | Only hashed IDs flow through; no new raw data; non-finite values and duplicate keys stop the run. | Pass |
| VII. Scope and test-first | Only FR-3 and FR-4 plus leakage checks; splits, models and evaluation excluded; tests precede code. | Pass |

Post-design re-check (after Phase 1): still passes. Amended 2026-11-30: the shuffled-label rule
changed (research.md R10), so the player-level bootstrap now arrives with the evaluation feature.

## Project Structure

### Documentation (this feature)

```text
specs/002-labels-and-features/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── cli.md
│   ├── feature-table.md
│   └── leakage.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
config.yaml                  # adds bootstrap and leakage sections
src/churn/
├── windows.py               # NEW: cutoff schedule and window boundaries, shared by gate, labels, features
├── labels.py                # NEW: active-player rows and churn label for a cutoff
├── features.py              # NEW: feature_columns(), history_before(), feature SQL, build, imputer
├── leakage.py               # NEW: mutations, checks, allow-list, bootstrap helper
├── gate.py                  # CHANGED: imports cutoff_schedule from windows.py (behavior unchanged)
├── config.py                # CHANGED: bootstrap and leakage settings; feature_days validation
├── ingest.py                # unchanged
└── cli.py                   # CHANGED: `churn build --config PATH`
tests/
├── helpers.py               # NEW: hand-made event logs and a temp-dir config for tests
├── test_windows.py          # NEW
├── test_labels.py           # NEW: boundary cases, horizon change
├── test_features.py         # NEW: hand-computed values for every feature, imputer
├── test_leakage.py          # NEW: mutation, sensitivity, label isolation, shuffled, suspicious
├── test_build.py            # NEW: end to end on the simulated data, determinism, errors
└── test_config.py           # CHANGED: new keys and validation
```

**Structure Decision**: Extend the single-project layout from the TRD (`labels.py`, `features.py`) with
`windows.py` (shared definitions) and `leakage.py` (checks). SQL stays as strings inside `features.py`
and `labels.py` so the one `event_time < cutoff` filter is a single, testable function.

## Complexity Tracking

No constitution violations; table intentionally empty.
