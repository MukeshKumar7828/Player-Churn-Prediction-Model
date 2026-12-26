# Tasks: Documentation and Release

Tests first (constitution Principle VII). Paths are relative to the repository root.

## Phase 1: Leakage results (US1)
- [X] T001 [US1] Write failing `tests/test_checks.py`: report holds both checks; a leaky feature exits 2; `evaluate` stops without a passing, current report; `all` runs `check` between split and train
- [X] T002 [US1] Implement `src/churn/checks.py` (training and validation rows only) writing `reports/leakage_report.json`
- [X] T003 [US1] Add `check` to `src/churn/cli.py` and `all`; gate `evaluate` in `src/churn/evaluate.py`
- [X] T004 [US1] Run `churn all` on default data so every report is current

## Phase 2: Documents (US2)
- [X] T005 [US2] Write failing `tests/test_docs.py`: blocks equal regenerated text; no decimal number outside blocks and code; required sections and "simulated" present; missing report fails
- [X] T006 [US2] Implement `src/churn/docs.py` and `churn docs`
- [X] T007 [US2] Write `README.md`
- [X] T008 [P] [US2] Write `MODEL_CARD.md`
- [X] T009 [P] [US2] Complete `DATA.md`

## Phase 3: Reproducibility (US3)
- [X] T010 [US3] Write `scripts/compare_reports.py` with tests in `tests/test_docs.py`
- [X] T011 [US3] Run `ruff`, `pytest --cov`, `scripts/check_tracked_files.py`
- [X] T012 [US3] Fresh-clone comparison per quickstart step 4 (needs the code committed by the owner)
