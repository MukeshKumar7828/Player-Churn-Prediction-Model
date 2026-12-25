# Data Model: Time-Ordered Splits and Held-Out Players

## Inputs (from feature 002)

- Table `features`: `player_hash`, `cutoff` (DATE), `label`, then `feature_columns` in order. Read only.
- `reports/feature_report.json`: `activity_days`, `horizon_days`, `feature_columns`, `cutoffs`
  (with dates), `data_origin`.

## Split names

`train`, `validation`, `test` (players not held out), `heldout_test` (held-out players, test period
only). A dropped cutoff has no split and no rows in `splits`.

## Cutoff assignment (per cutoff, defaults gap 14, val 2, test 2)

| Rule | Detail |
|------|--------|
| Test | latest `test_cutoffs` cutoffs |
| Validation | latest `val_cutoffs` cutoffs with `first_test - c >= gap_days` |
| Train | every cutoff with `first_validation - c >= gap_days` |
| Dropped | all other cutoffs |
| Error | train empty, or fewer cutoffs than test + validation: `InputError` "not enough cutoffs for splits: <n> available, <m> needed" |

With 12 weekly cutoffs: positions 1-6 train, 7 dropped, 8-9 validation, 10 dropped, 11-12 test.

## Held-out player

`is_heldout(player_hash, seed, share)`: HMAC-SHA256(key `split-heldout:<seed>`, `player_hash`),
first 8 bytes as unsigned big-endian integer `u`; held out when `u / 2**64 < share`. Seed is
`seeds[0]`.

## Table `splits`

| Column | Type | Rules |
|--------|------|-------|
| player_hash | string | Key part |
| cutoff | date | Key part; (player_hash, cutoff) unique |
| split | string | One of the four split names |

Rows sorted by (`cutoff`, `player_hash`). Rows of dropped cutoffs and held-out players' train and
validation rows are absent.

## Checks (all `CheckResult`, any failure stops the run before writing)

| Name | Passes when |
|------|-------------|
| one_split_per_row | no (player_hash, cutoff) appears twice |
| gap | first cutoff of each split minus last cutoff of the previous split is at least `gap_days`; `test` and `heldout_test` count as one period |
| heldout_isolated | no held-out player has a `train` or `validation` row |
| both_classes | `train`, `validation`, `test` and `heldout_test` each have label 0 and label 1 rows |

## Split report (`reports/split_report.json`)

| Field | Meaning |
|-------|---------|
| config | `gap_days`, `val_cutoffs`, `test_cutoffs`, `heldout_player_share`, `seed` |
| data_origin | `real` or `simulated` |
| splits | per split name: `cutoffs` (dates), `rows`, `players`, `churn_rate` |
| dropped_cutoffs | per cutoff in a gap: `cutoff` (date) and `rows` dropped |
| heldout | `players`, `share_actual`, `rows_dropped` (their train and validation rows) |
| checks | per check: `status` (`passed`) and `detail` |
| rows_in, rows_out | feature rows read, rows written to `splits` |

## Partitions (model inputs)

`Partitions(train, validation, test, heldout_test, columns, imputer)`: each frame has
`player_hash`, `cutoff`, `label` and `columns` in `feature_columns` order, imputed by an `Imputer`
fitted on `train` only. 

## Run record (`reports/run_<step>.json`, constitution Principle V)

Written at the end of `churn ingest`, `churn build` and `churn split`: `step`, `config` (the loaded
YAML), `config_path`, `data_hash` (from the quality report), `git_commit` ("unknown" outside a
repository), `seeds`, `versions` (Python and each dependency), `wall_clock_s`, `data_origin`. Sorted
keys, two-space indent. Time and commit vary by run, so these files are excluded from determinism
comparisons; every other report stays byte-identical.

## Configuration additions

`split.gap_days` (14, >= max(14, `windows.horizon_days`)), `split.val_cutoffs` (2, >= 2),
`split.test_cutoffs` (2, >= 2), `split.heldout_player_share` (0.2, in (0, 0.5]; 0 is rejected by Principle IV).
