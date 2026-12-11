# Contract: Feature table and Python interface

Column semantics and edge values are in [../data-model.md](../data-model.md); this file fixes the
names other features may rely on.

## Table `features`

Columns, in order: `player_hash`, `cutoff`, `label`, then every name returned by `features.feature_columns(settings, quality)`.
Key: (`player_hash`, `cutoff`). Sorted by (`cutoff`, `player_hash`). Values are unimputed; NULL appears only
in `mean_duration_{A}d` and `win_rate_{A}d`.

## Module `churn.windows`

- `cutoff_schedule(data_start, data_end, activity_days, horizon_days, cadence_days) -> list[date]`
- `activity_window(t, activity_days) -> (start, end)` half-open `[t - activity_days, t)`
- `outcome_window(t, horizon_days) -> (start, end)` half-open `[t, t + horizon_days)`

## Module `churn.labels`

- `label_rows(con, cutoff, settings) -> DataFrame` with columns `player_hash`, `cutoff`, `label`;
  one row per player active at `cutoff`.

## Module `churn.features`

- `feature_columns(settings, quality) -> tuple[str, ...]`: the ordered list and the single source of
  truth for feature names and order. There is no module-level constant.
- `history_before(cutoff) -> str`: the single SQL relation of events strictly before `cutoff`.
- `compute_features(con, cutoff, settings, columns) -> DataFrame`: `player_hash` plus the columns, for
  players active at `cutoff`.
- `build_feature_table(con, settings, quality) -> DataFrame`: labels joined to features for all cutoffs,
  sorted, key-checked and finite-checked.
- `Imputer.fit(train_rows) -> Imputer`; `Imputer.apply(rows) -> DataFrame`.

## Stability

Later features (splits, models, evaluation) MUST read the feature order from `feature_columns` and MUST
NOT reorder or add columns of their own to model inputs.
