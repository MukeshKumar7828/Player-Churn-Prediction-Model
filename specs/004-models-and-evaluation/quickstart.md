# Quickstart: validate feature 004

Setup: `uv sync --extra dev`, then from the repo root.

1. **Small end to end**: `churn all --config tests/ci_config.yaml` exits 0; `.ci_out/reports/`
   holds results.csv, comparisons.csv, evaluation.json, train_report.json and 3 figures, all
   marked simulated.
2. **Default data**: `churn all` finishes under 30 minutes (SC-001). Record the wall-clock time.
3. **Repeatable**: run `churn train` and `churn evaluate` again; results.csv is identical except
   `mlp` rows, which differ by at most 0.001.
4. **No test influence**: `pytest tests/test_models.py -k test_labels_do_not` shuffles test and held-out
   labels; settings, thresholds and predictions do not change (SC-003).
5. **Ranked list**: `churn rank --cutoff <a test cutoff>` prints players and both top rates.
6. **Errors**: `evaluate` after deleting the predictions, and `train` after changing
   `split.val_cutoffs` without re-splitting, exit 2 and name the step to rerun.
7. **Checks**: `ruff check .`, `ruff format --check .`, `pytest --cov=churn`,
   `python scripts/check_tracked_files.py`.

Formats: [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md).

## Result of the run on 2026-12-25 (default data, simulated)
- `churn all`: exit 0 in 668 s (limit 30 minutes).
- `churn evaluate` run again: results.csv and comparisons.csv identical.
- `churn rank --cutoff 2026-04-16`: observed churn 0.995 (top 10%), 0.970 (top 20%).
- Not repeated on default data: a second `churn train` (repeatability is covered by tests on small
  data). CI has not run these changes yet.
- The run used uncommitted code, so the run records name the previous commit.
