# Quickstart: validate feature 005

1. `churn all` exits 0; `reports/leakage_report.json` shows both checks passed.
2. `churn docs`, then `pytest tests/test_docs.py` passes.
3. Change one number in a README table: the test fails and names the block. Restore it.
4. Fresh clone (needs the code committed): clone to an empty folder, run `uv sync --extra dev` and
   `uv run churn all`, then from the original repo
   `python scripts/compare_reports.py <clone>/reports` exits 0. Record time and result here.
5. `ruff check .`, `pytest --cov=churn`, `python scripts/check_tracked_files.py`.

## Result of the fresh-clone run on 2026-12-25
- Commit `3543be1`, cloned from the local repository (not from GitHub) into an empty folder.
- `uv sync --extra dev`, then `uv run churn all`: exit 0 in 816 s (limit 45 minutes).
- Both leakage checks passed.
- `python scripts/compare_reports.py <clone>/reports`: results match (tolerance 0.001).
- The machine already had packages cached, so a first install elsewhere would take longer.
