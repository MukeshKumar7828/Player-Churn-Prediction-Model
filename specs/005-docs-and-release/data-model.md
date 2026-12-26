# Data Model: Documentation and Release

## Leakage report (`reports/leakage_report.json`, committed)
| Field | Meaning |
|---|---|
| data_origin | simulated or real |
| fingerprint | hash of data hash, feature report and split report |
| checks.shuffled_labels | status, detail (mean ROC-AUC, interval, shuffles, PR-AUC, base rate) |
| checks.suspicious_feature | status, detail, highest single-feature ROC-AUC and its name |

## Generated blocks
| Name | Source | In |
|---|---|---|
| base_rate | split_report.json | README, MODEL_CARD |
| test_results | results.csv (PR-AUC, ROC-AUC, Brier, lift at 10%) | README, MODEL_CARD |
| heldout_results | results.csv | README |
| comparisons | comparisons.csv (PR-AUC verdicts, test) | README |
| leakage | leakage_report.json | README |
