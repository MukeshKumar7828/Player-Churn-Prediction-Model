# Implementation Plan: Documentation and Release

**Branch**: `005-docs-and-release` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

## Summary
Run the leakage checks on the project data and save them, write README.md, MODEL_CARD.md and
DATA.md with generated result tables, test that they match `reports/`, and prove a fresh clone
reproduces the numbers.

## Technical Context
**Language/Version**: Python 3.11
**Primary Dependencies**: none new
**Storage**: Markdown documents; CSV and JSON in `reports/`
**Testing**: pytest
**Target Platform**: Windows (development), Linux (CI)
**Project Type**: command-line pipeline
**Performance Goals**: `churn all` under 30 minutes; fresh clone under 45 minutes
**Constraints**: submission 2026-12-28; no numbers typed by hand
**Scale/Scope**: 3 documents, 2 commands, 1 script

## Constitution Check
| Principle | Gate | Status |
|---|---|---|
| I Leakage-free | both checks run on project data and block evaluation | Pass (closes a gap from 002/004) |
| II Single source of truth | churn definition in README copied from the TRD; settings from config | Pass |
| III Honest claims | generated numbers, intervals, baselines, "simulated", limits | Pass |
| IV Fair comparison | best model picked on validation | Pass |
| V Reproducibility | fresh-clone comparison; reports from committed code | Pass |
| VI Data integrity | DATA.md completed before release; aggregates only | Pass |
| VII Scope, test-first | tests before code; no new modelling | Pass |

Re-checked after design: unchanged.

## Project Structure
```text
README.md, MODEL_CARD.md, DATA.md
src/churn/{checks,docs}.py, cli.py
scripts/compare_reports.py
tests/{test_checks,test_docs}.py
reports/leakage_report.json
.github/workflows/ci.yml   # unchanged: `churn all` and pytest already cover the new parts
```

## Build order
1. Leakage step and its gate.
2. Full run on default data, so the reports are current.
3. `docs` command and documentation test; write the three documents.
4. Fresh-clone comparison (after you commit).

## Complexity Tracking
No violations.
