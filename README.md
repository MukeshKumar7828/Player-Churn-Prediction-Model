# Player churn prediction

**All data and every result here are simulated.** No real players or real game are involved. The
project shows how to build and check a churn model without leaking the future into it.

<!-- results:base_rate -->
- Base rate (share of active players who churn, simulated): **0.300** over 112,039 rows; 0.329 in the test period.
- Best model, chosen on validation: **neural network** (validation PR-AUC 0.932).
<!-- /results -->

**Contents:** [Problem](#problem) · [Architecture](#architecture) · [Methodology](#methodology) ·
[Results](#results) · [Leakage checks](#leakage-checks) · [Limits](#limits) ·
[Reproduce](#reproduce) · [Project layout](#project-layout)

## Problem

Each week, rank the players who are still active by how likely they are to stop playing, so that a
team could look at the riskiest ones first.

## Definition of churn

- **Active at a cutoff:** at least one event in the 28 days before it.
- **Churned:** no event in the 14 days from the cutoff.
- **Cutoffs:** one every 7 days.

## Architecture

![Pipeline: raw events, ingest and data gate, labels and features, time-ordered splits, leakage
checks, five models, evaluation, reports and documents](docs/architecture.png)

One command, `churn all`, runs the steps in order. All of them read [config.yaml](config.yaml),
pass data through DuckDB tables and files, and stop with a non-zero exit code on bad input.

| Step | Command | What it does |
| --- | --- | --- |
| Ingest and data gate | `churn ingest` | Validates events, hashes player IDs, checks the data is large and clean enough |
| Labels and features | `churn build` | One row per active player per cutoff |
| Splits | `churn split` | Orders cutoffs in time and sets held-out players aside |
| Leakage checks | `churn check` | Both must pass before evaluation |
| Training | `churn train` | Fits, tunes and calibrates every model |
| Evaluation | `churn evaluate` | Metrics, intervals, comparisons and figures |

`churn docs` then writes the result tables in this file from `reports/`.

## Methodology

### 1. Data

A seeded simulator creates players who join, play, wind down and leave. No suitable real source was
used; see [DATA.md](DATA.md). The pipeline also accepts a real CSV or Parquet file, which must pass
the data gate and a recorded licence check.

### 2. Features

16 features, built only from events before the cutoff:

| Group | Features |
| --- | --- |
| Recency and tenure | `days_since_last_event`, `days_since_first_event_in_window`, `tenure_days` |
| Activity | `events_7d`, `events_14d`, `events_28d`, `active_days_28d`, `trend_7_vs_prev_21`, `gap_max_28d` |
| Behaviour | `mean_duration_28d`, `weekend_share_28d`, `win_rate_28d` |
| Data quality flags | `low_history`, `duration_missing`, `outcome_missing`, `tenure_censored` |

### 3. Splits

- Ordered in time: 6 training cutoffs, then 2 for validation, then 2 for test.
- A gap of 14 days separates the splits, so no label window reaches into the next one.
- 20% of players are kept out of training and validation, to test on unseen players.

### 4. Models

| Model | How it is fitted |
| --- | --- |
| Constant | Predicts the training churn rate |
| Recency rule | Uses days since the last event only |
| Logistic regression | Regularisation strength chosen on validation |
| Gradient boosting | 30 settings searched per seed |
| Neural network | Two hidden layers (64 and 32), dropout, early stopping |

Models are trained with 5 seeds. All see the same rows and columns. Hyperparameters, thresholds and
probability calibration are chosen on validation only.

### 5. Evaluation

- **Metrics:** PR-AUC (main), ROC-AUC, Brier score, calibration error, and recall, precision and
  lift for the riskiest 10% and 20%.
- **Intervals:** 95%, from 1000 bootstrap resamples of players.
- **Comparisons:** a model counts as better only when the interval of the paired difference
  excludes zero.

## Results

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

The same period, for held-out players:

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

**What this shows:** a rule that only looks at days since the last event is already very strong
here. The other models add a small amount on top of it.

| Precision and recall | Calibration | Lift |
| --- | --- | --- |
| ![Precision-recall curves](reports/figures/pr_curve.png) | ![Calibration curves](reports/figures/calibration.png) | ![Lift chart](reports/figures/lift.png) |

## Leakage checks

<!-- results:leakage -->
- Shuffled labels: **passed**. mean shuffled-label ROC-AUC 0.5000 over 50 shuffles, 95% interval [0.5000, 0.5000] must come within 0.005 of 0.5; mean PR-AUC 0.3435 (base rate 0.3387).
- Single feature: **passed**. The strongest one, `events_14d`, has validation ROC-AUC 0.939.
<!-- /results -->

- A single feature with validation ROC-AUC above `0.95` stops the run until a person reviews it.
- Automated tests change events after the cutoff and require every feature to stay identical.
- The shuffled-label rule was changed after it failed on a real dataset: random labels are now half
  ones and half zeros, each scored with its flip, within `0.005` of chance. The old rule's score
  followed the churn rate. The reason is recorded in the
  [research note](specs/002-labels-and-features/research.md).

## Limits

- The results describe the simulator, not real players.
- The top of the ranking is unrealistically easy: the simulator makes players wind down their
  activity for 10 days before they leave.
- There are only two test cutoffs.
- Intervals cover which players were sampled, not differences between time periods.
- Segment results, feature ablations, feature importance and error analysis were not done.
- These are predictions of who stops playing. They say nothing about why, or what would keep them.

## Reproduce

Needs [uv](https://docs.astral.sh/uv/) and `Python 3.11` or newer.

```
uv sync --extra dev
uv run churn all
```

The second command took about 12 minutes on an 8-thread laptop CPU. It writes `reports/`. Use
`uv`: a plain `pip install` on Linux downloads the much larger GPU build of PyTorch.

Other commands: `uv run churn rank --cutoff 2026-04-16` prints the ranked list, `uv run churn docs`
refreshes the result tables, and `uv run pytest` runs the tests.

## Project layout

| Path | Contents |
| --- | --- |
| `src/churn/` | Pipeline code; models are in `src/churn/models/` |
| `tests/` | Unit, leakage, documentation and reproducibility tests |
| `reports/` | Committed results and figures |
| `specs/` | Specification, plan and tasks for each of the 5 features |
| `scripts/` | Repository checks and the fresh-clone comparison |

Stack: Python, DuckDB, pandas, scikit-learn, PyTorch (CPU), pytest, ruff and GitHub Actions.

More: [MODEL_CARD.md](MODEL_CARD.md) · [DATA.md](DATA.md) · [GLOSSARY.md](GLOSSARY.md) ·
[LICENSE](LICENSE)
