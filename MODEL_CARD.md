# Model card: player churn models

**Trained and tested on simulated data only.**

## Intended use

A demonstration of a leakage-controlled churn pipeline: rank simulated players by the risk of
having no activity in the next 14 days.

## Not for

- Decisions about real players, of any kind.
- Claims about any real game or company.
- Explaining why someone leaves, or predicting whether an intervention would keep them.
- Automated action against or for an individual player.

## Models

Recency rule, logistic regression, gradient boosting and a small neural network (two hidden layers,
processor only). All see the same rows and columns. Each is calibrated on validation data.

## Data

Simulated events from this project's simulator; see [DATA.md](DATA.md). Time-ordered train,
validation and test periods, plus players held out of training.

## Metrics

<!-- results:base_rate -->
- Base rate (share of active players who churn, simulated): **0.300** over 112,039 rows; 0.329 in the test period.
- Best model, chosen on validation: **neural network** (validation PR-AUC 0.932).
<!-- /results -->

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

## Limits

- Simulated behaviour is far more regular than real behaviour, so these scores would not carry over.
- Two test cutoffs; intervals cover player sampling only.
- No results by player segment, so fairness across kinds of player is unknown.
- Probabilities are calibrated on two validation weeks and would drift over time.
