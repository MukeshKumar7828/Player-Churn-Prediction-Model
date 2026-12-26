# CLI contract

All commands take `--config PATH` (default `config.yaml`), write `reports/run_<step>.json`, log
row counts, and exit 0 (success), 2 (input or config error) or 3 (data gate failed, real data).

| Command | Reads | Writes | Stops with 2 when |
|---|---|---|---|
| `churn train` | features, splits | predictions, manifest, train_report.json | splits missing or stale |
| `churn evaluate` | predictions | results.csv, comparisons.csv, evaluation.json, figures/*.png | predictions missing, stale or not matching splits |
| `churn rank --cutoff YYYY-MM-DD [--model NAME] [--limit N]` | predictions | the run record only | unknown cutoff or model, stale predictions |
| `churn all` | raw or simulated events | everything above | first failing step; its code is returned |

`rank` defaults to the model with the best **validation** PR-AUC and to 20 rows. It sorts by raw score and prints player
codes, probability, and the observed churn rate in the top 10% and 20% of that cutoff.
Simulated data prints the "SIMULATED DATA" banner on every command.
