# Implementation Plan: Time-Ordered Splits and Held-Out Players

**Branch**: `003-time-ordered-splits` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-time-ordered-splits/spec.md`

## Summary

Add `churn split`: it reads the `features` table from feature 002, assigns whole cutoffs to train,
validation and test in time order with a 14-day gap (dropping the cutoffs in each gap), holds out a
fixed 20% of players by a seeded keyed hash, checks the result, and writes a `splits` table and
`reports/split_report.json`. A `load_partitions` helper gives later model features identical,
imputed train, validation, test and held-out-test frames. Decisions are in [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11

**Primary Dependencies**: DuckDB, pandas, NumPy, PyYAML (existing); standard-library `hmac` and
`hashlib` for the held-out hash. No new dependency.

**Storage**: Same DuckDB file (`data/work/events.duckdb`); new table `splits`; JSON report
`reports/split_report.json`.

**Testing**: pytest on hand-made feature tables with paper-worked assignments (written before the
code), plus end to end on the simulated CI config; coverage at or above 85% on `splits.py`
(constitution quality gate).

**Target Platform**: Laptop CPU; Linux CI; Windows developer machine.

**Project Type**: Single Python package, extends the `churn` command line.

**Performance Goals**: Under 1 minute on the default simulated data (about 112,000 rows), SC-008.

**Constraints**: 16 GB RAM; files and tables only; deterministic; no network; $0.

**Scale/Scope**: up to about 10^6 player-cutoff rows; one split assignment per run.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Leakage-free | Imputation fitted on train rows only (`load_partitions`); a 14-day gap keeps each split's outcome windows from running into the next split's cutoffs. | Pass |
| II. Definitions are the source of truth | Gap, cutoff counts, held-out share and seed from config; gap must be at least 14 days and at least the horizon; paper-worked tests before code. | Pass |
| III. Honest claims | Report gives rows, players and churn rate per split, dropped items and `data_origin`; held-out group reported separately. | Pass |
| IV. Fair, time-ordered comparison | Splits by cutoff date only, gap of at least 14 days, no row in two splits, random splits forbidden, fixed 20% of players by seeded hash held out of train and validation; one `load_partitions` for every model. | Pass |
| V. Reproducibility and purity | Files in and out, idempotent, sorted, row counts logged, exit codes 0 and 2; `run_<step>.json` written by ingest, build and split (closes a gap left by features 001 and 002). | Pass |
| VI. Data integrity and privacy | Only hashed IDs; the held-out hash is keyed and one-way; failed checks stop the run. | Pass |
| VII. Scope and test-first | FR-5 and FR-13 only; models and evaluation excluded; tests precede code. | Pass |

Post-design re-check (after Phase 1): still passes. Note: the TRD's `split.min_val_cutoffs` and
`split.min_test_cutoffs` are named `val_cutoffs` and `test_cutoffs` (research.md R2).

## Project Structure

### Documentation (this feature)

```text
specs/003-time-ordered-splits/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   └── splits.md
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks output
```

### Source Code (repository root)

```text
config.yaml                  # adds the split section
src/churn/
├── runinfo.py               # NEW: run record for every command (Principle V)
├── splits.py                # NEW: assign_cutoffs, heldout_players, build_splits, checks, report, load_partitions
├── config.py                # CHANGED: Split settings and validation
├── cli.py                   # CHANGED: `churn split --config PATH`; run record after each command
└── leakage.py, features.py  # unchanged (CheckResult and Imputer reused)
tests/
├── test_runinfo.py          # NEW: run record fields
├── test_splits.py           # NEW: paper-worked assignment, held-out players, checks, partitions
├── test_build.py            # CHANGED: end to end ingest, build, split, run records
├── test_labels.py, test_ingest.py, test_simulate.py  # CHANGED: gap >= horizon; skip run records
└── test_config.py           # CHANGED: split keys and validation
.github/workflows/ci.yml     # CHANGED: `churn split` smoke step
```

**Structure Decision**: One new module `splits.py`, named in the TRD and the constitution's coverage
gate; everything else extends existing modules.

## Complexity Tracking

No constitution violations; table intentionally empty.
