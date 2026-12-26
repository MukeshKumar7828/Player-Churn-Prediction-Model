# CLI contract

| Command | Reads | Writes | Stops with 2 when |
|---|---|---|---|
| `churn check` | features, splits | leakage_report.json, run record | a check fails, or splits missing or stale |
| `churn docs` | reports/ | the generated blocks in README.md and MODEL_CARD.md | a report or a marker is missing |

`churn all` becomes: ingest, build, split, check, train, evaluate. `churn evaluate` also stops with
2 when the leakage report is missing, failed or stale. `all` does not rewrite documents.

`python scripts/compare_reports.py OTHER_REPORTS_DIR` exits 0 when both result tables agree within
0.001, else 1 and lists the differences.
