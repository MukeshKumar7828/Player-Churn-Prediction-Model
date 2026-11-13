# Implementation Plan: Data Gate and Ingest

**Branch**: `001-data-gate-ingest` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-data-gate-ingest/spec.md`

## Summary

Build the first two pipeline steps of the churn project: `churn ingest` loads raw player events,
validates and anonymises them into a local analytic store, writes a data-quality report, then runs
the data gate (five pre-registered thresholds) and writes a gate report. A seeded simulator emits
synthetic events in the same raw format when `simulate: true`, so the fallback path exercises the
same code. The approach follows the TRD: DuckDB for storage and SQL, one strict YAML config, files
in and files out, exit codes 0/2/3. Details and rejected alternatives are in [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11

**Primary Dependencies**: DuckDB, pandas, NumPy, PyYAML; dev: pytest, pytest-cov, ruff. Versions
pinned in a lock file at skeleton setup (constitution TODO).

**Storage**: DuckDB file `data/work/events.duckdb` (git-ignored); JSON reports under `reports/`.

**Testing**: pytest with a seeded synthetic fixture and crafted defect files; coverage reported
(ingest and gate are held to the 85% bar the constitution sets for later core modules).

**Target Platform**: Laptop CPU; Linux CI; macOS expected; Windows best effort (developer machine).

**Project Type**: Single Python package with a command-line entry point (`churn`).

**Performance Goals**: Simulated ingest plus gate under 5 minutes (SC-006); real-data ingest well
under 10 minutes so the 30-minute full-pipeline budget stays feasible.

**Constraints**: 16 GB RAM; no network at run time once raw files are cached; $0 tooling; raw IDs
never written after ingest; deterministic outputs.

**Scale/Scope**: Gate threshold implies at least 5,000 active players per weekly cutoff over 10+
cutoffs, so roughly 10^5 to 10^7 event rows; one source per run.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Leakage-free | No features built here. Gate computes churn counts with the project definitions and never feeds modeling. The cutoff filter is written once in `gate.py`. Relies on the Principle I wording in constitution v1.0.1, which lets the gate count events. | Pass |
| II. Single source of truth | Definitions and thresholds read from `config.yaml`; strict key validation; boundary cases tested. | Pass |
| III. Honest claims | Gate report states measured values and limits; simulated runs labeled "simulated". | Pass |
| IV. Fair comparison | Not applicable (no models). | N/A |
| V. Reproducibility and purity | Files in/out, idempotent, seeded simulator, row counts logged, exit codes 0/2/3. | Pass |
| VI. Data integrity, licensing, privacy | Every drop and flag counted with balance; licence field gates the run; salted hashed IDs; raw data git-ignored; thresholds read from config, not loosened in code. | Pass |
| VII. Scope and test-first | Only FR-1, FR-2, FR-18; tests precede code per TRD order steps 1 to 3. | Pass |

Post-design re-check (after Phase 1): still passes. One interpretation to note: SC-005 ("zero raw
IDs written") applies to real player identifiers. The simulator's raw file holds synthetic IDs only;
recorded in research.md (R9).

## Project Structure

### Documentation (this feature)

```text
specs/001-data-gate-ingest/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── cli.md
│   ├── inputs.md
│   └── reports.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
pyproject.toml
uv.lock                      # pinned dependency versions
config.yaml
DATA.md                      # licence record plus sampling notes
.gitignore                   # data/, .env, .salt
.github/workflows/ci.yml     # lint, tests with coverage, smoke run, tracked-file check
scripts/check_tracked_files.py  # fails on tracked files over 5 MB or under data/
src/churn/
├── __init__.py
├── config.py                # strict YAML loader, typed settings, window validation
├── ingest.py                # read, normalise UTC, dedupe, flag, anonymise, write store and quality report
├── gate.py                  # cutoffs, active/churn counts, thresholds, licence check, gate report
├── simulate.py              # seeded labeled event generator (raw format)
├── errors.py                # ConfigError, InputError (exit 2); exit 3 comes from decide_exit
├── log.py                   # row-count logging shared by every step
└── cli.py                   # `churn ingest --config PATH`
tests/
├── fixtures/                # crafted defect files with known counts
├── ci_config.yaml
├── test_config.py
├── test_ingest.py
├── test_gate.py
└── test_simulate.py
data/                        # git-ignored except README
reports/                     # quality_report.json, gate_report.json
```

**Structure Decision**: Single-project layout from the TRD, restricted to the modules this feature
needs (`config`, `ingest`, `gate`, `simulate`, `cli`). Later features add `labels`, `features`,
`splits`, `models/`, `evaluate`, `report`.

## Complexity Tracking

No constitution violations; table intentionally empty.
