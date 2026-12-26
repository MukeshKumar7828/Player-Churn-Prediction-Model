---
description: "Task list for Models and Evaluation"
---

# Tasks: Models and Evaluation

**Input**: Design documents from `/specs/004-models-and-evaluation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution Principle VII requires tests written from the definitions before
the code they verify; write each test task first and see it fail.

**Format**: `[ID] [P?] [Story] Description`. [P] = different files, no open dependency. Paths are
relative to `C:\Users\Mukes\projects\player-churn\`.

## Phase 1: Setup

- [X] T001 Run `uv sync --extra dev`, then `pytest` and `ruff check .` on branch `004-models-and-evaluation`; record the passing test count as the baseline under this task (baseline: 257 passed, ruff clean)

## Phase 2: Foundational (blocks all stories)

- [X] T002 Add failing tests to `tests/test_config.py`: defaults of the `models` and `eval` blocks exactly as in plan.md "New config" except `models.mlp.enabled` false; unknown keys and empty lists rejected; `search_size`, `max_iter`, `iter_step`, `max_epochs`, `patience`, `batch_size`, `calibration_bins` >= 1; `calibration_folds` >= 2; `top_k` values in (0, 1]; `c_values` > 0; `dropout` in [0, 1); `max_skipped_share` in [0, 1]; `config.yaml` and `tests/ci_config.yaml` load
- [X] T003 Add `Models` and `Eval` settings to `src/churn/config.py`, the `models:` and `eval:` blocks to `config.yaml`, and to `tests/ci_config.yaml`: `seeds: [0, 1]`, `bootstrap.resamples: 50`, `search_size: 3`, `max_iter: 50`, `max_epochs: 5` (after T002)
- [X] T004 [P] Write failing `tests/test_metrics.py`: PR-AUC, ROC-AUC, Brier, 10-bin calibration table and expected calibration error, recall/precision/lift at 10% and 20% equal paper-worked values on a fixture of at most 20 rows with its arithmetic in comments; every weighted metric equals the unweighted one on physically repeated rows; `ceil(k x weighted rows)` with the boundary row counted partly; ties broken by the given key; one-class input returns None
- [X] T005 Implement `src/churn/metrics.py` (pure NumPy, weights = row multiplicities, research R5) until T004 passes

**Checkpoint**: config and metrics are trusted.

## Phase 3: User Story 1 - Baselines and logistic regression (P1, MVP)

**Goal**: first publishable result: constant, rule and logistic regression with intervals.

**Independent test**: `churn train` then `churn evaluate` on the CI config writes `results.csv`
with every metric, interval, base rate, row and player count.

- [X] T006 [P] [US1] Write failing `tests/test_models.py`: probabilities finite and in [0, 1]; scaling fitted on train only; rule score is `days_since_last_event` with best-F1 and top-10% thresholds from validation; `C` chosen by validation PR-AUC; calibration method picked by Brier on 5 player-level validation folds then refitted on all validation; a sigmoid fit with a negative slope is rejected and isotonic used; `constant` predicts the train base rate
- [X] T007 [P] [US1] Write failing `tests/test_eval.py`: a player's rows move together in every resample; same seed gives the same interval; no interval with a note below `min_group_players` or when skipped one-class resamples exceed `max_skipped_share`; groups under 500 rows noted `segment under 500 rows`; `results.csv` columns, sort order and 6 decimals per data-model.md; "simulated" in outputs
- [X] T008 [US1] Implement `src/churn/models/__init__.py` and `models/base.py`: `Fitted` with `score(df)`, `predict_proba(df)`, `info`, and fold-based isotonic/sigmoid calibration (contracts/models.md, research R4)
- [X] T009 [P] [US1] Implement `src/churn/models/constant.py` and `models/rule.py` with `fit(train_df, val_df, config, seed)` (after T008)
- [X] T010 [P] [US1] Implement `src/churn/models/logistic.py`: standardise on train, L2, `class_weight="balanced"`, `C` from config (after T008)
- [X] T011 [US1] Implement `src/churn/train.py`: rows only through `load_partitions`; each model per seed; write predictions Parquet through DuckDB, then `manifest.json` last with the fingerprint of research R8; write `reports/train_report.json` with `beats_constant` (validation PR-AUC above the validation base rate); log row counts
- [X] T012 [US1] Add to `tests/test_models.py`: shuffling test and held-out labels changes no chosen setting, threshold, calibration or `score`/`probability` value (SC-003) in a test named `test_test_labels_do_not_change_choices`; two runs give identical predictions; make it pass in `src/churn/train.py`
- [X] T013 [US1] Implement `src/churn/evaluate.py`: read predictions only; stop (exit 2) when missing, stale or keys differ from table `splits`; paired player bootstrap per group with one count matrix (seed = first config seed); mean over seeds with `seed_min`/`seed_max`; write `reports/results.csv` and `reports/evaluation.json` (calibration bins, skipped counts, warnings, "network not built" when `mlp.enabled` is false)
- [X] T014 [US1] Add `train` and `evaluate` commands with console summaries and the SIMULATED DATA banner to `src/churn/cli.py`, with exit-code tests in `tests/test_models.py` and `tests/test_eval.py`

**Checkpoint**: MVP. Stop and check validation numbers in `train_report.json`, and run `evaluate` on
the CI config only. Do not run `evaluate` on default data before T029.

## Phase 4: User Story 2 - Gradient boosting and fair comparison (P2)

**Goal**: the headline comparison.

**Independent test**: results show boosting with seed spread and a paired verdict against each model.

- [X] T015 [P] [US2] Add failing tests to `tests/test_models.py`: exactly `search_size` distinct settings per seed, drawn from the config lists; `early_stopping` is False; iteration count and winner come from validation PR-AUC; same seed gives same model
- [X] T016 [P] [US2] Add failing tests to `tests/test_eval.py`: differences use the same resamples; interval containing 0 gives `no clear difference`; lower is better for `brier` and `ece`; held-out rows never merged into `test`
- [X] T017 [US2] Implement `src/churn/models/gbm.py` per research R1 (`class_weight="balanced"`, score every `iter_step`, refit the winner) and register it in `src/churn/train.py`
- [X] T018 [US2] Add all pairwise comparisons to `src/churn/evaluate.py`, writing `reports/comparisons.csv`

**Checkpoint**: all Must models (FR-6 to FR-8) and the comparison work.

## Phase 5: User Story 3 - Neural network (P3, first to cut)

**Goal**: PyTorch MLP on the same inputs.

**Independent test**: results show `mlp` over the config seeds; two runs agree within 0.001.

- [X] T019 [US3] Add `torch` to `pyproject.toml` with the CPU index for uv (research R2), update `uv.lock`, add `torch` to `PACKAGES` in `src/churn/runinfo.py`, and in `.github/workflows/ci.yml` install the CPU wheel before `pip install -e ".[dev]"`; `uv sync --extra dev` is the documented install
- [X] T020 [US3] Write failing tests in `tests/test_repro.py`: same seed gives metrics within 0.001; training stops after `patience` epochs without better validation PR-AUC and restores the best weights; `mlp.enabled: false` skips it
- [X] T021 [US3] Implement `src/churn/models/mlp.py` (standardise on train, config network settings, positive-class weight, one thread, deterministic algorithms) and register it in `src/churn/train.py`
- [X] T022 [US3] Time one seed on default data with `train`, deciding from training time only (do not run `evaluate` on default data); if 5 seeds exceed 10 minutes lower `models.mlp.max_epochs`; set `models.mlp.enabled: true` as default in `src/churn/config.py` and `config.yaml`, update the default in `tests/test_config.py`, and note the timing in `specs/004-models-and-evaluation/research.md`

**Checkpoint**: four models, or the network is left off and the report says so.

## Phase 6: User Story 4 - Report, ranked list and one command (P4)

**Goal**: something a reviewer can read and rerun.

**Independent test**: `churn all --config tests/ci_config.yaml` produces tables, 3 figures and a
ranked list.

- [X] T023 [US4] Add `matplotlib` to `pyproject.toml` and `uv.lock` and to `PACKAGES` in `src/churn/runinfo.py`
- [X] T024 [US4] Write failing `tests/test_report.py`: `pr_curve.png`, `calibration.png`, `lift.png` written and titled "simulated" for simulated data; `rank` lists by raw score with observed top-10% and 20% churn rates, defaults to the best validation model, unknown cutoff or model exits 2; `all` runs five steps, writes a run record for each and returns the first failing code
- [X] T025 [US4] Implement `src/churn/report.py` (figures from saved predictions, `Agg` backend; ranked list) and call the figures from `evaluate` in `src/churn/cli.py`
- [X] T026 [US4] Add `rank` and `all` commands to `src/churn/cli.py` per contracts/cli.md; `all` writes `run_<step>.json` for each of the five steps
- [X] T027 [US4] In `.github/workflows/ci.yml` replace the three smoke steps with `churn all --config tests/ci_config.yaml` and add a 85% coverage check for `labels.py`, `features.py`, `splits.py` and `evaluate.py`

## Phase 7: Polish

- [X] T028 [P] Add model and metric terms to `GLOSSARY.md`; report wording describes prediction only, never cause (FR-017)
- [X] T029 Run every step of `specs/004-models-and-evaluation/quickstart.md` on default data; record the `churn all` wall-clock time (< 30 minutes) there. This is the first and only default-data test evaluation; any model or config change made after it must be stated in the report
- [X] T030 Run `ruff check .`, `ruff format --check .`, `pytest --cov=churn`, `python scripts/check_tracked_files.py`; keep the default-data `reports/` outputs for commit

## Dependencies and order

- Phase 1 -> 2 -> US1. US2, US3 and US4 each need US1; US3 does not need US2. US4 needs
  whichever models exist. Polish last.
- Within a story: tests, then code. `train.py`, `evaluate.py`, `cli.py` are shared, so their tasks
  run one at a time.
- Parallel pairs: T004 with T002; T006 with T007; T009 with T010; T015 with T016.

## Implementation strategy

MVP is Phases 1 to 3. Then boosting (required), then report and CI (Phase 6), then the network.
If the date is at risk, skip Phase 5: nothing else depends on it.

**Order for the deadline**: run Phase 6 before Phase 5.
