# Research: Models and Evaluation

Measured on 2026-12-24 (default simulated data: 50,847 train, 14,251 validation, 10,444 test rows,
16 features, 8 threads, scikit-learn 1.9.1).

## R1 Boosting fits and iteration count
- **Decision**: `early_stopping=False` (the default `auto` holds out random rows above 10,000
  rows, which Principle IV forbids). Fit `max_iter=300`, read validation PR-AUC every 10
  iterations from the staged predictions, keep the best count, refit the winning setting with it.
- **Measured**: 2.5 to 3.7 s per fit, 3.0 to 4.2 s with staged scoring. 30 settings x 5 seeds is
  about 10 minutes.
- **Note**: below 200,000 rows with all features used, the seed changes only which settings are
  drawn, so the seed spread for boosting is search variability. The report says so.
- **Rejected**: library early stopping (random rows); one search shared by all seeds (no spread).

## R2 PyTorch without CUDA
- **Decision**: dependency `torch`, resolved for uv from the CPU index
  (`[[tool.uv.index]] pytorch-cpu`, `explicit = true`, `[tool.uv.sources]`). CI uses pip, which
  ignores uv sources, so it installs torch from the CPU index before `pip install -e .[dev]`.
- **Checked**: `torch 2.16.0+cpu` and `matplotlib 3.11.2` resolve for Python 3.11.
- **Install**: `uv sync --extra dev` is the documented install. The README (feature 005) says a
  plain `pip install` on Linux downloads the GPU build.
- **Determinism**: `use_deterministic_algorithms(True)`, one thread, a seeded generator for batch
  order; tolerance 0.001 per metric.
- **Measured**: one seed on default data takes 12.5 s (best epoch 23 of 33), so 5 seeds are about
  1 minute and `max_epochs` stays 100. No test result was read to decide this.

## R3 Which score each metric uses
- **Decision**: PR-AUC, ROC-AUC, recall, precision and lift rank by the **raw** score. Brier score
  and calibration use the calibrated probability.
- **Rationale**: isotonic calibration maps many scores to one value; ranking those ties at random
  changes rank metrics for a reason unrelated to the model.
- **Departs from the TRD**, which computes PR-AUC from calibrated probabilities.

## R4 Calibration choice
- **Decision**: 5 player-level folds inside validation (keyed hash, first seed). Fit isotonic and
  sigmoid on four folds, score Brier on the fifth; pick the lower mean; refit on all validation.
  A sigmoid fit with a negative slope is rejected (it would reverse the order) and isotonic is used.

## R5 Fast paired bootstrap
- **Decision**: draw one matrix of player counts per group (seed = first config seed) and use the
  counts as row weights. Each score is sorted once; PR-AUC, ROC-AUC, Brier, calibration error and
  top-k are computed from cumulative weights in NumPy. All models reuse the same matrix, so
  differences are paired by construction.
- **Check**: a test compares each weighted metric with the same metric on physically repeated rows.
- **Top-k**: `ceil(k x weighted rows)` per cutoff; the row crossing the boundary counts partly.
  Ties are broken by a seeded random key that stays fixed across resamples.
- **Rejected**: scikit-learn metrics per resample (too slow for 4 models x 5 seeds x 1,000).

## R6 Seeds
The reported value is the mean over seeds; `seed_min`/`seed_max` show the range. Each resample
also averages over seeds, so the interval describes the same quantity. The rule and logistic
regression are deterministic and show a zero range.

## R7 Saved artifacts
Predictions go to Parquet through DuckDB (no new dependency). Fitted models are **not** saved:
evaluation reads predictions only. The TRD's `models/` folder waits for permutation importance.

## R8 Stale predictions
`manifest.json` stores a fingerprint of data hash, split report, feature columns, seeds and model
settings. `evaluate` and `rank` stop when it differs from the current one.
