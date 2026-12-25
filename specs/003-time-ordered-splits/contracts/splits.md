# Contract: Module `churn.splits`

Names later features (models, evaluation) may rely on.

- `SPLIT_NAMES = ("train", "validation", "test", "heldout_test")`
- `assign_cutoffs(cutoffs, settings) -> dict[date, str]`: split name per kept cutoff; dropped
  cutoffs absent. Raises `InputError` when there are not enough cutoffs.
- `is_heldout(player_hash, seed, share) -> bool`
- `build_splits(features, settings, quality, feature_report) -> (assignment DataFrame, report dict)`: runs every check and
  raises `InputError` on the first failure.
- `load_partitions(con, settings) -> Partitions`: the only way models read rows; imputation fitted
  on `train`.

## Stability

Models MUST take their rows from `load_partitions` and MUST NOT re-split, resample or re-impute.
Hyperparameters, thresholds and calibration use `validation` only; `test` and `heldout_test` are
scored once per final configuration (constitution Principle IV).
