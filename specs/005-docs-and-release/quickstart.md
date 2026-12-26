# Quickstart: validate feature 005

1. `churn all` exits 0; `reports/leakage_report.json` shows both checks passed.
2. `churn docs`, then `pytest tests/test_docs.py` passes.
3. Change one number in a README table: the test fails and names the block. Restore it.
4. Fresh clone (needs the code committed): clone to an empty folder, run `uv sync --extra dev` and
   `uv run churn all`, then from the original repo
   `python scripts/compare_reports.py <clone>/reports` exits 0. Record time and result here.
5. `ruff check .`, `pytest --cov=churn`, `python scripts/check_tracked_files.py`.
