# Glossary

Abbreviations and labels used in the specs, plans and task lists of this project.

## Task and requirement IDs

| Label | Meaning | Example |
|-------|---------|---------|
| T001, T002, ... | A task in a feature's `tasks.md`, numbered in execution order. A trailing letter (T028a, T030a) is a task added later without renumbering. | T013 Implement `labels.py` |
| [P] | The task can run in parallel with others: different files, no dependency on unfinished tasks. | `T003 [P] Write failing tests/test_windows.py` |
| [US1], [US2], [US3] | The user story the task belongs to. Setup, Foundational and Polish tasks carry no story label. | `T012 [P] [US1] ...` |
| US1, US2, US3 | User Story 1, 2, 3 in a `spec.md`. | US3 = prove no leakage |
| P1, P2, P3 | Story priority. P1 is the most important; every P1 story alone should be a usable slice. | User Story 1 (Priority: P1) |
| FR-001, FR-002, ... | A functional requirement in a feature's `spec.md` (three-digit numbering, restarts per feature). | FR-021 |
| FR-1, FR-2, ... | A functional requirement in the original PRD (one digit, project-wide). Not the same numbers as the spec's FR-001 series. | PRD FR-3 = churn label |
| NFR-1, NFR-2, ... | A non-functional requirement in the PRD (quality, privacy, performance). | NFR-6 = privacy |
| SC-001, SC-002, ... | A success criterion in a feature's `spec.md`: a measurable outcome. | SC-009 = build under 5 minutes |
| Must / Should / Could / Conditional | PRD requirement priority. Must = project fails without it; Should = cut first if time runs short; Could = nice to have; Conditional = only if a trigger happens (FR-18, the simulator). | FR-9 (MLP) is Should |

## Spec Kit steps

| Label | Meaning |
|-------|---------|
| `/speckit-constitution` | Write or amend the project rulebook. |
| `/speckit-specify` | Write a feature spec (what and why). |
| `/speckit-clarify` | Ask up to 5 questions to remove ambiguity from a spec. |
| `/speckit-plan` | Write the plan (how): research, data model, contracts, quickstart. |
| `/speckit-tasks` | Turn the plan into a numbered task list. |
| `/speckit-analyze` | Read-only consistency check across spec, plan and tasks. |
| `/speckit-implement` | Carry out the tasks. |
| Spec, plan, tasks | The three core files in each `specs/NNN-name/` folder. |
| 001, 002 | Feature numbers: 001 data gate and ingest, 002 labels and features. |

## Document labels

| Label | Meaning |
|-------|---------|
| PRD | Product Requirements Document: what to build and when it counts as done. |
| TRD | Technical Requirements Document: how to build it, and the fixed definitions. |
| R1, R2, ... R14 | Numbered decisions in a feature's `research.md` (decision, rationale, alternatives). |
| Q1, Q2, Q3 | Clarification questions asked during `/speckit-clarify`, recorded under "Clarifications" in the spec. |
| Principle I to VII | The seven rules in the project constitution. |
| v2.0.0 | Constitution version. PATCH = wording fix, MINOR = new guidance, MAJOR = changed or removed principle. |

## Analysis finding IDs

These come from `/speckit-analyze`. The letter is the category, and the numbers restart on every run, so an ID is only meaningful within one report.

| Prefix | Category | Meaning |
|--------|----------|---------|
| C | Constitution | Conflicts with a MUST rule; always critical. |
| A | Ambiguity or duplication | Vague wording, or two statements saying the same thing. |
| I | Inconsistency | Two files disagree (names, values, wording). |
| U | Underspecified | A decision or value is missing. |
| G | Coverage gap (feature 001 report) | A requirement without a task, or a task without a requirement. |
| T | Task coverage (feature 002 report) | Same idea as G, in the second report. |
| N | New finding | Issue found on a re-run. |

| Severity | Meaning |
|----------|---------|
| CRITICAL | Breaks a constitution rule or blocks the baseline; fix before implementing. |
| HIGH | Conflicting or untestable requirement. |
| MEDIUM | Naming drift, thin edge-case coverage. |
| LOW | Wording or style; does not affect execution order. |

## Project terms

| Term | Meaning |
|------|---------|
| t | A cutoff: a weekly moment where features stop and the outcome window starts. |
| A | Activity window length in days (default 28). A player is active at t if they had an event in [t - A, t). |
| H | Churn horizon in days (default 14). Churned means no event in [t, t + H). |
| S | The shortest feature window (default 7 days), used for the trend feature. |
| W | Any feature window length from config (default 7, 14, 28). |
| [a, b) | Half-open window: includes a, excludes b. An event exactly at b is outside. |
| Cutoff schedule | The weekly list of cutoffs: first one A days after data start, last one with a full horizon inside the data. |
| Base rate | The share of rows that churn; the score a model must beat. |
| Leakage | A model input that carries information from the future. |
| Mutation test | Change events at or after the cutoff and require identical features. |
| Sensitivity check | Change events before the cutoff and require at least one feature to move (proves the mutation test can fail). |
| Label isolation | Changes that should not touch the outcome window must not change any label. |
| Shuffled-label check | Train on random half-and-half labels, each with its flip, 50 fits in total; the average ROC-AUC must be within 0.005 of 0.5 (chance). |
| Suspicious-feature check | One feature alone scoring ROC-AUC above 0.95 is treated as likely leakage until a person reviews it. |
| Allow-list | Config entries (feature, reason, date) recording that a person reviewed a suspicious feature. |
| Imputation | Filling missing values (here with medians from training rows only). |
| Data gate | Five pass/fail checks on whether the data is usable (players, cutoffs, churn rate, invalid share, licence). |
| Simulator | Seeded fake-event generator used when no real data passes the gate; outputs are labeled "simulated". |

## Metrics and statistics

| Abbreviation | Meaning |
|--------------|---------|
| PR-AUC | Precision-recall area under the curve (average precision); the main metric, always shown beside the base rate. |
| ROC-AUC | Area under the ROC curve; 0.5 is chance, 1.0 is perfect. |
| AP | Average precision, scikit-learn's version of PR-AUC. |
| Interval (95%) | Bootstrap interval from the 2.5th to the 97.5th percentile. |
| Bootstrap | Resampling players with replacement to see how much a number would wobble. |
| MLP | Multi-layer perceptron: the small neural network model. |
| GRU | A sequence neural network; optional and likely cut. |
| Constant predictor | Gives every player the training churn rate: the floor every model must beat. |
| Recency rule | Ranks players by days since their last event. |
| Brier score | Mean squared gap between predicted probability and outcome; lower is better. |
| Calibration | Turning model scores into probabilities that match observed churn rates. |
| ECE | Expected calibration error: average gap between predicted and observed churn over 10 bins. |
| Recall / precision at 10% | Among the riskiest 10% at each cutoff: share of all churners caught / share who churn. |
| Lift | Precision at the top divided by the overall churn rate. |
| Paired comparison | Two models scored on the same resamples; "better" only if the interval of the difference excludes 0. |
| Seed range | Lowest and highest value across the 5 seeds, shown beside the bootstrap interval. |

## Tools and engineering terms

| Abbreviation | Meaning |
|--------------|---------|
| CI | Continuous integration: GitHub Actions checks that run on every push. |
| TDD | Test-driven development: write failing tests before the code. |
| MVP | Minimum viable project: the smallest set of Must items that is shippable. |
| UTC | Coordinated Universal Time; every timestamp is stored in it. |
| HMAC | Keyed hash used to turn player IDs into anonymous codes. |
| DuckDB | The single-file analytics database holding the events and features. |
| ruff | Python linter and formatter run in CI. |
| uv | Tool that writes the `uv.lock` file pinning dependency versions. |
| Split | Train, validation or test: a group of whole cutoffs, in time order. Table `splits` records each row's group. |
| Gap | Days between the last cutoff of one split and the first of the next; at least 14 and at least the horizon. Cutoffs inside it are dropped. |
| Held-out players | A fixed 20% of players, chosen by a keyed hash with the first seed, kept out of train and validation. |
| heldout_test | The held-out players' test-period rows, scored and reported beside the main test result. |
| Partitions | The imputed train, validation, test and held-out frames every model reads (`load_partitions`). |
| Run record | `reports/run_<step>.json`: config, data hash, git commit, seeds, versions, run time. |
| LF / CRLF | Line-ending styles; Git warns about them on Windows. Harmless. |

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success (or a gate failure tolerated because `simulate: true`). |
| 2 | Input, schema or config error. |
| 3 | Data gate failed on real data. |
