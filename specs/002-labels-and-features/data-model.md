# Data Model: Churn Labels and Leakage-Free Features

## Inputs (from feature 001)

- Table `events`: `player_hash`, `event_time` (UTC), `event_type`, `duration_s` (nullable),
  `duration_flag`, `outcome` (nullable). Read only.
- `reports/quality_report.json`: `data_origin`, `data_end`, `optional_fields.{duration_s,outcome}.kept`.

## Cutoff

A UTC midnight date. Schedule from `windows.cutoff_schedule(data_start, data_end, activity_days,
horizon_days, cadence_days)`: first = data start date plus `activity_days`; last = data end date plus
one day minus `horizon_days`; spaced `cadence_days` (all from config).

## Player-cutoff row (table `features`)

| Column | Type | Rules |
|--------|------|-------|
| player_hash | string | Key part. Active at the cutoff: at least one event in `[t - activity_days, t)`. |
| cutoff | date | Key part. (player_hash, cutoff) is unique; the build stops on duplicates. |
| label | integer 0 or 1 | 1 if no event in `[t, t + horizon_days)`; an event exactly at `t` makes it 0; an event exactly at `t + horizon_days` does not count (label 1). |
| feature columns | float or integer | In `feature_columns` order. No NaN or infinity anywhere; only `mean_duration_{A}d` and `win_rate_{A}d` may be NULL before imputation. |

Rows sorted by (`cutoff`, `player_hash`). A player whose first event is at or after `t` has no row.

## Feature columns (defaults: A = 28, windows 7, 14, 28, S = 7)

| Order | Column | Definition | Edge value |
|-------|--------|------------|-----------|
| 1 | days_since_last_event | `t` minus latest event before `t`, in days | always defined (active) |
| 2 | days_since_first_event_in_window | `t` minus earliest event in `[t-A, t)`, in days | always defined |
| 3-5 | events_7d, events_14d, events_28d | events in `[t-W, t)` | 0 when none |
| 6 | active_days_28d | distinct UTC dates with an event in `[t-A, t)` | at least 1 |
| 7 | trend_7_vs_prev_21 | `events_7d/7 - (events_28d - events_7d)/21` | 0 when no change |
| 8 | gap_max_28d | longest gap between consecutive events in `[t-A, t)`, days | 0 for one event |
| 9 | mean_duration_28d | mean of non-NULL `duration_s` in the window | NULL if none; median on impute, `duration_missing` = 1 |
| 10 | weekend_share_28d | share of window events on Saturday or Sunday (UTC) | 0 when none |
| 11 | win_rate_28d | wins / (wins + losses) in the window | NULL if no decided match; median on impute, `outcome_missing` = 1 |
| 12 | tenure_days | `t` minus earliest event ever before `t`, in days | capped by data start |
| 13 | low_history | 1 if exactly one event in the window | 0 or 1 |
| 14 | duration_missing | 1 if `mean_duration` is NULL | 0 or 1 |
| 15 | outcome_missing | 1 if `win_rate` is NULL | 0 or 1 |
| 16 | tenure_censored | 1 if the earliest event ever seen is on the data start date | 0 or 1 |

Optional-feature rule: if `duration_s` is not kept, columns 9 and 14 do not exist; if `outcome` is not
kept, columns 11 and 15 do not exist. Order of remaining columns is unchanged.

Feature windows apply only to events strictly before `t` (the single filter `event_time < t`).

## Imputer

- `fit(train_rows)`: median of `mean_duration_{A}d` and `win_rate_{A}d` over non-NULL training values;
  stores them.
- `apply(rows)`: fills NULLs with the stored medians; unchanged values stay unchanged; raises if a median
  is undefined (all training values NULL).
- After `apply`, no column contains NULL, NaN or infinity.

## Feature report (`reports/feature_report.json`)

| Field | Meaning |
|-------|---------|
| data_origin | `real` or `simulated` |
| cutoffs | List with `cutoff`, `rows`, `churned` |
| rows_total, base_rate | Total rows and overall churn share |
| feature_columns | Ordered list actually used |
| dropped_features | Optional features dropped, with reason |
| checks | `unique_key`, `non_finite` (always run, with result), `suspicious_feature` (`passed` or `skipped`, with detail; a failing check stops the run with exit 2 and no report is written) |
| horizon_days, activity_days | Windows used |

## Leakage check result

`CheckResult(name, passed, detail)`: `name` is one of `future_mutation`, `sensitivity`,
`label_isolation`, `shuffled_labels`, `suspicious_feature`; `detail` names the feature or counts that
caused a failure.

## Configuration additions

`bootstrap.resamples` (1000); `leakage.suspicious_auc` (0.95);
`leakage.shuffles` (50, minimum 50); `leakage.reviewed_features` (list of
`{feature, reason, reviewed}` entries, default empty). `windows.feature_days` must contain
`windows.activity_days`, and its smallest value must be below `activity_days`.

## State flow

`events` + `quality_report.json` → cutoffs → per-cutoff active rows and labels (`labels.py`) and
features (`features.py`) → joined, checked, written to `features` and `feature_report.json`.
