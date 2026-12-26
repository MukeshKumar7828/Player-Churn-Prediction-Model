# Player churn prediction

**All data and every result here are simulated.** No real players or real game are involved. The
project shows how to build and check a churn model without leaking the future into it.

## Problem

Each week, rank the players who are still active by how likely they are to stop playing, so that a
team could look at the riskiest ones first.

## Definition of churn

- **Active at a cutoff:** at least one event in the 28 days before it.
- **Churned:** no event in the 14 days from the cutoff.
- **Features:** 16 of them, built only from events before the cutoff.

## Results

<!-- results:base_rate -->
- Base rate (share of active players who churn, simulated): **0.300** over 112,039 rows; 0.329 in the test period.
- Best model, chosen on validation: **neural network** (validation PR-AUC 0.932).
<!-- /results -->

Test period, players the models could have seen before:

<!-- results:test_results -->
Simulated data: 10,444 rows from 5,487 players, base rate 0.329.

| Model | PR-AUC | 95% interval | ROC-AUC | Brier | Lift at top 10% |
| --- | --- | --- | --- | --- | --- |
| Constant (base rate) | 0.329 | 0.317 to 0.341 | 0.500 | 0.224 | 0.94 |
| Recency rule | 0.913 | 0.905 to 0.921 | 0.933 | 0.080 | 3.03 |
| Logistic regression | 0.927 | 0.919 to 0.933 | 0.951 | 0.075 | 3.03 |
| Gradient boosting | 0.927 | 0.918 to 0.934 | 0.951 | 0.074 | 3.03 |
| Neural network | 0.928 | 0.921 to 0.935 | 0.951 | 0.074 | 3.03 |
<!-- /results -->

The same period, for a fixed share of players kept out of training and validation:

<!-- results:heldout_results -->
Simulated data: 2,649 rows from 1,398 players, base rate 0.333.

| Model | PR-AUC | 95% interval | ROC-AUC | Brier | Lift at top 10% |
| --- | --- | --- | --- | --- | --- |
| Constant (base rate) | 0.333 | 0.310 to 0.357 | 0.500 | 0.225 | 1.08 |
| Recency rule | 0.923 | 0.909 to 0.937 | 0.942 | 0.076 | 3.01 |
| Logistic regression | 0.936 | 0.922 to 0.948 | 0.958 | 0.071 | 3.01 |
| Gradient boosting | 0.936 | 0.923 to 0.948 | 0.957 | 0.071 | 3.00 |
| Neural network | 0.936 | 0.923 to 0.948 | 0.957 | 0.071 | 3.00 |
<!-- /results -->

A model counts as better only when the 95% interval of the paired difference excludes zero.

<!-- results:comparisons -->
| PR-AUC comparison | Test | Held-out players |
| --- | --- | --- |
| Recency rule vs logistic regression | logistic regression better by 0.0133 | logistic regression better by 0.0122 |
| Recency rule vs gradient boosting | gradient boosting better by 0.0132 | gradient boosting better by 0.0125 |
| Recency rule vs neural network | neural network better by 0.0148 | neural network better by 0.0126 |
| Logistic regression vs gradient boosting | no clear difference | no clear difference |
| Logistic regression vs neural network | neural network better by 0.0016 | no clear difference |
| Gradient boosting vs neural network | no clear difference | no clear difference |
<!-- /results -->

Figures: [precision and recall](reports/figures/pr_curve.png),
[calibration](reports/figures/calibration.png), [lift](reports/figures/lift.png).

**What this shows:** a rule that only looks at days since the last event is already very strong
here. The other models add a small amount on top of it.

## Leakage checks

<!-- results:leakage -->
- Shuffled labels: **passed**. mean shuffled-label ROC-AUC 0.5050 over 50 shuffles, 95% interval [0.4935, 0.5165] must contain 0.5; mean PR-AUC 0.3516 (base rate 0.3387).
- Single feature: **passed**. The strongest one, `events_14d`, has validation ROC-AUC 0.939.
<!-- /results -->

Automated tests also change events after the cutoff and require every feature to stay identical.

## Limits

- The results describe the simulator, not real players.
- The top of the ranking is unrealistically easy: the simulator makes players wind down their
  activity for 10 days before they leave.
- There are only two test cutoffs.
- Intervals cover which players were sampled, not differences between time periods.
- Segment results, feature ablations, feature importance and error analysis were not done.
- These are predictions of who stops playing. They say nothing about why, or what would keep them.

## How it works

`ingest → build → split → check → train → evaluate`, all driven by [config.yaml](config.yaml).

- Splits are ordered in time, with a gap of at least 14 days between them.
- Hyperparameters, thresholds and calibration are chosen on validation only.
- See [MODEL_CARD.md](MODEL_CARD.md), [DATA.md](DATA.md) and [GLOSSARY.md](GLOSSARY.md).

## Reproduce

Needs [uv](https://docs.astral.sh/uv/) and `Python 3.11` or newer.

```
uv sync --extra dev
uv run churn all
```

The second command took about 12 minutes on an 8-thread laptop CPU. It writes `reports/`. Use
`uv`: a plain `pip install` on Linux downloads the much larger GPU build of PyTorch.

Other commands: `uv run churn rank --cutoff 2026-04-16` prints the ranked list, `uv run churn docs`
refreshes the tables above, and `uv run pytest` runs the tests.
