# Contract: Leakage checks

All checks live in `churn.leakage` and return `CheckResult(name, passed, detail)`.

## Fixture checks (automated tests)

- `check_future_mutation(con, settings, columns, cutoff, mode)`: `mode` is `delete`, `duplicate` or
  `shift_later`. Builds features for `cutoff` from the original events and from a copy in which every event
  at or after `cutoff` is mutated. Passes only if the two feature tables are exactly equal.
- `check_sensitivity(con, settings, columns, cutoff)`: mutates events before `cutoff`; passes only if at
  least one feature value changes (proves the mutation check can fail).
- `check_label_isolation(con, settings, cutoff)`: duplicates every pre-cutoff event one hour earlier;
  passes only if all labels are identical.
- The mutation checks accept an optional `feature_fn` (`label_fn` for label isolation) so tests
  can inject a leaky variant.
- `check_shuffled_labels(train, val, fit_score, seed, shuffles)`:
  - `train`: DataFrame with `label` and the feature columns; `val`: the same, for validation rows.
  - `fit_score(train_rows, train_labels, val_rows) -> array` of validation scores, supplied by the
    caller. It is called once per shuffle and MUST learn from `train_labels`; `train_rows` is passed
    without its label column.
  - Draws `shuffles` permutations of the training labels from `seed`. Passes when the 95%
    t-interval of the mean validation ROC-AUC contains 0.5. The detail also gives the mean PR-AUC
    and the base rate. Callers take `seed` from config `seeds` and `shuffles` from
    `leakage.shuffles` (at least 50).
  - Raises `ValueError` for fewer than 2 shuffles; fails when validation has only one class.

## Per-build checks

- `check_unique_key(table)`: passes when (`player_hash`, `cutoff`) has no duplicates.
- `check_finite(table, columns)`: passes when no feature value is NaN or infinite; detail names the first
  offending feature and the count.
- `check_suspicious_features(val, columns, settings)`: ROC-AUC of each single feature on validation rows,
  as `max(auc, 1 - auc)`; fails for any feature above `leakage.suspicious_auc` that is not in
  `leakage.reviewed_features`.

## Allow-list entry (config.yaml)

```yaml
leakage:
  suspicious_auc: 0.95
  reviewed_features:
    - feature: gap_max_28d
      reason: written reason a person reviewed
      reviewed: 2026-11-12
```

An entry counts only if `feature` is non-empty, `reason` is non-empty and `reviewed` is an ISO date.
Unknown keys inside an entry are rejected.
