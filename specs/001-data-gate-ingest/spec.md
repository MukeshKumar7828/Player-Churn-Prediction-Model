# Feature Specification: Data Gate and Ingest

**Feature Branch**: `001-data-gate-ingest`

**Created**: 2026-11-12

**Status**: Draft

**Input**: User description: "Data gate and ingest for Player Churn Prediction (PRD FR-1, FR-2, plus FR-18 simulator fallback): load raw player events, normalise to UTC, drop and count exact duplicates, flag invalid events, write a data-quality report, and run the data gate (5,000+ active players per cutoff, 10+ weekly cutoffs, churn rate 5% to 80%, under 5% invalid events, licence recorded in DATA.md) printing pass/fail per threshold with the reason; exit code 3 on gate failure unless simulate is true. Real-data-or-simulator decision due 2026-11-22."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Check a real data sample against the gate (Priority: P1)

The builder points the pipeline at a raw sample of player events and gets a clear pass or fail for
each data threshold, with the measured value, the threshold and the reason for any failure. This
tells them whether the source is usable before any modeling work starts.

**Why this priority**: The whole project depends on a usable data source. The real-data-or-simulator
decision is due 2026-11-22, and nothing else can start without this answer.

**Independent Test**: Run the gate on a small crafted sample for which each threshold's measured
value is known by hand. Delivers a go/no-go decision on its own.

**Acceptance Scenarios**:

1. **Given** a sample meeting all thresholds and a completed licence record, **When** the gate runs,
   **Then** every threshold shows PASS with its measured value and the overall result is pass.
2. **Given** a sample with only 3,000 active players at one cutoff, **When** the gate runs, **Then**
   that threshold shows FAIL naming the cutoff, the measured count and the minimum of 5,000.
3. **Given** a sample failing one or more thresholds and simulation not enabled, **When** the gate
   runs, **Then** the run stops with the gate-failure exit code and lists every failing threshold.
4. **Given** the licence field in the data record is empty, **When** the gate runs, **Then** the
   licence check fails with a message saying the licence has not been recorded.

---

### User Story 2 - Ingest and validate raw events with a quality report (Priority: P1)

The builder loads raw player events and receives a cleaned event set plus a data-quality report that
counts every row dropped or flagged and the reason, so no row is lost silently.

**Why this priority**: The gate reads the quality report, and every later step depends on clean,
UTC-normalised events with identifiers already anonymised.

**Independent Test**: Ingest a small file seeded with known defects (duplicates, missing IDs, future
timestamps, mixed time zones, unknown event types, negative durations). The report counts must match
the seeded defects exactly.

**Acceptance Scenarios**:

1. **Given** events with timestamps in mixed time zones, **When** ingested, **Then** all stored
   times are in UTC and represent the same instants.
2. **Given** exact duplicate rows, **When** ingested, **Then** duplicates are removed and the report
   counts how many.
3. **Given** rows with a missing player ID or a timestamp after the data's end date, **When**
   ingested, **Then** those rows are dropped and counted separately by reason.
4. **Given** rows with unknown event types or negative or implausibly long durations, **When**
   ingested, **Then** they are counted and flagged, never silently kept as valid.
5. **Given** any input, **When** ingest finishes, **Then** rows in equals rows kept plus rows
   dropped, and the report shows this balance.
6. **Given** raw player IDs, **When** ingest finishes, **Then** only anonymised IDs exist in the
   output and no raw ID is written to disk.

---

### User Story 3 - Fall back to a labeled simulator (Priority: P2)

If no real source passes the gate by 2026-11-22, the builder switches on simulation and gets
synthetic events in the same raw format. The rest of the pipeline runs unchanged, and every output
is marked "simulated".

**Why this priority**: It is the planned fallback that keeps the project on schedule, but it is only
needed when the real-data path fails.

**Independent Test**: Enable simulation, run ingest and the gate, and confirm the same checks run
on synthetic events, a gate failure does not stop the run, and outputs are labeled "simulated".

**Acceptance Scenarios**:

1. **Given** simulation is enabled, **When** ingest runs, **Then** synthetic events are produced in
   the raw event format with known, documented structure and pass the same validation checks as
   real data.
2. **Given** simulation is enabled and a gate threshold fails, **When** the gate runs, **Then** the
   failure is reported but the run continues with exit code success.
3. **Given** simulation is enabled, **When** any report or output is written, **Then** it is
   labeled "simulated".
4. **Given** the same configuration and seed, **When** the simulator runs twice, **Then** it
   produces identical events.

---

### Edge Cases

- Empty or unreadable input file: stop with an input-error exit code naming the path and cause.
- Missing required column or wrong type: stop at ingest naming the column; nothing downstream runs.
- Invalid-event share above the allowed maximum: stop and report, not just warn.
- Data span too short for 10 weekly cutoffs (28-day first cutoff, 14-day last cutoff margin): the
  cutoff-count threshold fails with the measured number of available cutoffs.
- Out-of-order rows: sorted before measurement, without being counted as defects.
- Optional columns (duration, outcome) present for under 95% of rows: dropped, and the report says so.
- Rerunning ingest on the same input and configuration overwrites outputs with identical content.
- A churn rate exactly at 5% or 80%: inside the range (bounds inclusive).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST load raw player events (player ID, event time, event type, optional
  duration, optional outcome) from a local file or a locally cached source response.
- **FR-002**: System MUST normalise all event times to UTC.
- **FR-003**: System MUST remove exact duplicate rows and count them.
- **FR-004**: System MUST drop and count rows with a missing player ID, and rows with a timestamp
  after the data's end date, and rows whose event time is missing or cannot be parsed, each by reason.
- **FR-005**: System MUST count and flag unknown event types and negative or implausibly long
  durations rather than silently keeping them as valid. Outcome values other than win, loss or
  unknown MUST be mapped to unknown and counted, and timestamps without a time zone MUST be
  interpreted in a configured zone and counted.
- **FR-006**: System MUST sort out-of-order rows by time before any measurement.
- **FR-007**: System MUST write a data-quality report with the count of every dropped or flagged row
  by reason and a row balance (rows in = kept + dropped).
- **FR-008**: System MUST replace player IDs with salted anonymised IDs at ingest, with the salt held
  outside the repository, and MUST NOT write raw IDs to disk after ingest.
- **FR-009**: System MUST apply optional duration and outcome fields only if present in at least 95%
  of rows; otherwise drop them and state so in the report.
- **FR-010**: System MUST run the data gate after ingest and evaluate, from configuration values:
  active players per cutoff (at least 5,000), number of weekly cutoffs (at least 10), overall churn
  rate (between 5% and 80% inclusive), invalid-event share (under 5%), and licence recorded.
- **FR-011**: System MUST write a gate report listing each threshold's measured value, its limit,
  PASS or FAIL, and the reason for each failure, and MUST print the same to the console.
- **FR-012**: System MUST fail the licence check when the licence field in the data record (source,
  terms link, date read, allowed use) is empty or incomplete. For simulated data the check MUST be reported as not applicable and MUST NOT fail.
- **FR-013**: System MUST stop with a distinct gate-failure exit code when any threshold fails and
  simulation is off, with a distinct input-error exit code for missing files or schema mismatches,
  and success otherwise.
- **FR-014**: System MUST produce labeled synthetic events in the raw format when simulation is
  enabled, deterministically from the configured seed, and MUST mark every output "simulated".
- **FR-015**: System MUST read all thresholds, windows and seeds from the single configuration file,
  rejecting unknown keys and impossible values before doing any work.
- **FR-016**: System MUST log row counts in and out for each step, and rerunning with the same
  inputs and configuration MUST overwrite outputs with identical content.
- **FR-017**: System MUST NOT write raw data into version control, and MUST NOT ingest names,
  emails or chat text.

### Key Entities

- **Raw event**: one match or session by a player, with player ID, UTC time, event type, and
  optional duration and outcome.
- **Cleaned event set**: validated, de-duplicated, UTC-normalised events with anonymised player IDs.
- **Data-quality report**: counts of every row dropped or flagged by reason and the row balance.
- **Gate report**: for each threshold, the measured value, the limit, PASS or FAIL, the reason, and
  the overall result.
- **Data record (DATA.md)**: source, terms link, date read, allowed use, sampling method and bias,
  collection dates, and whether data is real or simulated.
- **Configuration**: the single file holding windows, thresholds, seeds and the simulation switch.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a crafted sample with known defects, the quality report's counts match the seeded
  defects exactly (100% agreement) and the row balance holds.
- **SC-002**: For each of the five thresholds, a crafted sample that passes and one that fails
  produce the correct PASS or FAIL and name the failing threshold.
- **SC-003**: A builder can make the real-data-or-simulator decision from the gate report alone,
  without opening raw data, by 2026-11-22.
- **SC-004**: Two runs with the same input, configuration and seed produce identical reports and
  event sets.
- **SC-005**: Zero raw player IDs appear in any file written by the run.
- **SC-006**: With simulation enabled, the full ingest and gate run completes in under 5 minutes on
  a laptop and every produced output carries the "simulated" label.
- **SC-007**: Every row removed or flagged is accounted for in the report; no unexplained row loss.

## Assumptions

- The builder runs the pipeline locally on a laptop; no service or network access is needed once
  raw files are cached.
- "Active player per cutoff" and "weekly cutoff" follow the project definitions: a player is active
  at cutoff t with at least one event in the 28 days before t; cutoffs are weekly, the first at least
  28 days after data start and the last at most the data end minus the 14-day horizon.
- The overall churn rate for the gate uses the project churn definition (no event in the 14 days
  after the cutoff) over all active player-cutoff rows.
- "Implausibly long" duration has a configured upper limit of 86,400 seconds (24 hours), fixed before looking at any data.
- The licence check verifies the record is filled in; whether the terms actually allow the use is a
  manual judgement made and recorded by the builder before any large download.
- Sorting out-of-order rows is a normal correction and is not counted as a defect; all other
  corrections are counted.
- Label and feature construction, splits and modeling are out of scope for this feature.
- The data source itself is not yet chosen; the feature works on any source that supplies the raw
  event format.
- SC-005 covers real player identifiers. Simulated runs write synthetic `sim_` IDs, which are not
  personal data; simulated raw files are marked by their `sim_` IDs, their folder and a sidecar note.
- The configured data end date is inclusive of that whole UTC day, so the "data end" used for the
  last-cutoff rule is the following midnight and the last cutoff is at most that moment minus the
  14-day horizon.
- The data end date is required only for real data; simulation derives it from the simulator settings.
