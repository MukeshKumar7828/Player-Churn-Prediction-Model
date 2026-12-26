# Data Model: Models and Evaluation

## Predictions (`data/work/predictions/<model>_<seed>.parquet`, git-ignored)
| Column | Type | Rule |
|---|---|---|
| player_hash | text | from partitions |
| cutoff | date | unique with player_hash |
| split | text | train, validation, test, heldout_test |
| label | 0/1 | copied from partitions |
| score | float | finite; higher means more likely to churn |
| probability | float | calibrated, in [0, 1] |

`model` is `constant`, `rule`, `logistic`, `boosting` or `mlp`. Row count equals the splits table.

## Manifest (`data/work/predictions/manifest.json`)
`fingerprint`, `models`, `seeds`. Written last, so an interrupted run leaves no valid manifest.

## Train report (`reports/train_report.json`, committed)
Per model and seed: chosen settings, iterations or epochs, calibration method, validation PR-AUC
and Brier, `beats_constant`. Rule: best-F1 and top-10% thresholds. Plus `data_origin`, fingerprint.

## Results (`reports/results.csv`, committed)
`model, group, metric, value, ci_low, ci_high, seed_min, seed_max, base_rate, rows, players, note`
- group: `test`, `heldout_test`
- metric: `pr_auc, roc_auc, brier, ece, recall_at_10, precision_at_10, lift_at_10,
  recall_at_20, precision_at_20, lift_at_20`
- empty interval only with a `note` (too few players, too many skipped resamples)
- `note` also carries `segment under 500 rows`
- sorted by group, model, metric; 6 decimals

## Comparisons (`reports/comparisons.csv`, committed)
`group, metric, model_a, model_b, difference, ci_low, ci_high, verdict`
for every pair of the four models. verdict: `a better`, `b better`, `no clear difference`
(for brier and ece, lower is better).

## Evaluation detail (`reports/evaluation.json`, committed)
`data_origin`, calibration bins per model and group, skipped resample counts, warnings
(model not beating constant), "network not built" when `models.mlp.enabled` is false.
