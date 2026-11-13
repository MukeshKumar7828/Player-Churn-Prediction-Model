# data/

Local working data only. Everything here except this file is git-ignored.

- Never commit raw events, the DuckDB store or simulated files.
- Cite the data source and its licence in `DATA.md` before any large download.
- `data/work/` holds the DuckDB store written by `churn ingest`.
- `data/simulated/` holds synthetic events written when `simulate: true`.
