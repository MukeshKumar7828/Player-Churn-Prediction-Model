# Implementation Plan: Models and Evaluation

**Branch**: `004-models-and-evaluation` | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)

## Summary
Add `churn train`, `evaluate`, `rank` and `all`. Four models plus a constant floor read rows only
through `load_partitions`, make every choice on validation, and save predictions. Evaluation
reads those files, computes metrics with a paired player bootstrap, and writes committed tables
and figures.

## Technical Context
**Language/Version**: Python 3.11
**Primary Dependencies**: existing (DuckDB, pandas, NumPy, PyYAML, scikit-learn, SciPy) plus
PyTorch (CPU) and matplotlib
**Storage**: DuckDB work file; Parquet predictions under `data/work/`; CSV, JSON, PNG in `reports/`
**Testing**: pytest, pytest-cov
**Target Platform**: Windows (development), Linux (CI); CPU only
**Project Type**: command-line pipeline
**Performance Goals**: `churn all` under 30 minutes on default data
**Constraints**: $0, no GPU, deterministic outputs
**Scale/Scope**: about 112,000 rows, 16 features, 5 seeds, 1,000 resamples

## Constitution Check
| Principle | Gate | Status |
|---|---|---|
| I Leakage-free | rows only via `load_partitions`; scaling on train only; build's leakage checks run first | Pass |
| II Single source of truth | all search values, shares, folds and seeds in `config.yaml`; unknown keys stop | Pass |
| III Honest claims | base rate and rule baseline beside every result; paired intervals; "simulated" everywhere | Pass |
| IV Fair comparison | four models, same rows and columns; choices on validation only; no library early stopping | Pass |
| V Reproducibility | files between steps; fit/predict_proba; run records; CPU deterministic torch | Pass |
| VI Data integrity | predictions git-ignored; reports hold aggregates only | Pass |
| VII Scope, test-first | tests before code; network built last and can be switched off | Pass |

Re-checked after design: unchanged.

## Project Structure
```text
src/churn/
├── models/{__init__,base,constant,rule,logistic,gbm,mlp}.py
├── train.py       # runs models, writes predictions, manifest, train report
├── metrics.py     # weighted metrics (pure)
├── evaluate.py    # bootstrap, comparisons, result tables
├── report.py      # figures and ranked list
├── cli.py         # train, evaluate, rank, all
└── config.py      # new `models` and `eval` blocks
tests/{test_models,test_metrics,test_eval,test_report,test_repro}.py
config.yaml, tests/ci_config.yaml, pyproject.toml, uv.lock, .github/workflows/ci.yml
```

## New config
```yaml
models:
  logistic: {c_values: [0.01, 0.1, 1, 10]}
  boosting: {search_size: 30, learning_rate: [0.03, 0.05, 0.1], max_leaf_nodes: [15, 31, 63],
             min_samples_leaf: [20, 50, 100], l2: [0, 1, 10], max_iter: 300, iter_step: 10}
  mlp: {enabled: true, hidden: [64, 32], dropout: 0.2, learning_rate: 0.001,
        weight_decay: 0.0001, batch_size: 512, max_epochs: 100, patience: 10}
eval: {top_k: [0.1, 0.2], calibration_bins: 10, calibration_folds: 5,
       min_segment_rows: 500, min_group_players: 10, max_skipped_share: 0.01}
```
`tests/ci_config.yaml` uses 2 seeds, 50 resamples, 3 settings, 50 iterations and 5 epochs.

## Build order (tests first at each step)
1. Config blocks and weighted metrics with paper-worked fixtures.
2. Constant, rule, logistic, calibration, `train` (User Story 1).
3. `evaluate` with bootstrap and results table (User Story 1: first publishable result).
4. Boosting and comparisons (User Story 2).
5. Network (User Story 3; cut here if the date is at risk).
6. Figures, `rank`, `all`, CI (User Story 4).

## Complexity Tracking
No constitution violations. Two departures from the TRD: rank metrics use raw scores
([research R3](research.md)); fitted models are not saved (R7).
