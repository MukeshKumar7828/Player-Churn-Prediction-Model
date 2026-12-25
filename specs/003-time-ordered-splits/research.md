# Research: Time-Ordered Splits and Held-Out Players

No NEEDS CLARIFICATION remain. Items below record the choices the spec left to design.

## R1. Assignment walks backwards from the latest cutoff

- **Decision**: Sort the cutoffs that exist in the feature report. Test = the latest
  `split.test_cutoffs` cutoffs. Validation = the latest `split.val_cutoffs` cutoffs that are at
  least `split.gap_days` before the first test cutoff. Train = every cutoff at least `gap_days`
  before the first validation cutoff. Every other cutoff is dropped. Stop with `InputError` if train
  would be empty.
- **Rationale**: TRD splits section ("at least 2 cutoffs to test (latest), at least 2 to validation,
  the rest to train. Any cutoff within 14 days after the last cutoff of a split is dropped").
  Walking backwards fixes test and validation first, as the TRD orders them. With 12 weekly cutoffs
  and a 14-day gap: 6 train, 1 dropped, 2 validation, 1 dropped, 2 test.
- **What the gap guarantees**: the last training cutoff t has its outcome window [t, t + 14d), which
  ends where the first validation cutoff begins, so no event used for a training label lies in any
  validation outcome window. Validation features (28-day look-back) do overlap training outcome
  windows; that is allowed, because those events are in the past at the validation cutoff. The TRD's
  wording ("no outcome window ... reaches into the next split's feature window") overstates this,
  and the README must use the accurate statement above.
- **Alternatives**: Fractions of rows or of time (uneven cutoffs per split, harder to reason about).

## R2. Configuration keys

- **Decision**: New section `split` with `gap_days` (14), `val_cutoffs` (2), `test_cutoffs` (2),
  `heldout_player_share` (0.2). Validation: `gap_days >= max(14, windows.horizon_days)` (constitution Principle IV requires at
  least 14 days whatever the horizon); both counts `>= 2`; share in `(0, 0.5]` (0 is rejected because
  Principle IV requires a held-out group). Unknown keys rejected as in features 001 and 002.
- **Rationale**: FR-013. The TRD lists `split.min_val_cutoffs` and `split.min_test_cutoffs`; the spec
  reads them as exact counts, so the keys drop the misleading `min_` prefix. This is the only
  departure from TRD naming and is recorded here.
- **Alternatives**: Keep the TRD names (a key called "min" that is the exact count invites misuse).

## R3. Held-out players by keyed hash

- **Decision**: For each distinct `player_hash` in the feature table, compute HMAC-SHA256 with key
  `split-heldout:<seed>` (seed = first value of config `seeds`), read the first 8 bytes as an
  unsigned integer, and hold the player out when that value divided by 2^64 is below
  `heldout_player_share`.
- **Rationale**: FR-005 and TRD ("hashing the player ID with the config seed"). Deterministic,
  independent of row order and of which other players exist, so adding data never reshuffles
  earlier choices. Standard library only.
- **Alternatives**: Seeded random sample of players (depends on player order and count); modulo of
  the stored hash (no seed, so not configurable).

## R4. Held-out rows outside the test period

- **Decision**: Held-out players' rows in train or validation cutoffs are removed from the
  `splits` table and counted in the report as `heldout_rows_dropped`. Their test-period rows get
  split `heldout_test`; everyone else's test rows get `test`.
- **Rationale**: Spec FR-006 and TRD ("Their rows appear only in the test period").

## R5. Where results live

- **Decision**: Table `splits` (`player_hash`, `cutoff` DATE, `split` VARCHAR) in the same DuckDB
  file, sorted by (`cutoff`, `player_hash`), dropped and recreated each run; report
  `reports/split_report.json` with sorted keys, two-space indent, trailing newline.
- **Rationale**: Files in, files out; same conventions as features 001 and 002 (Principle V).

## R6. Checks reuse CheckResult

- **Decision**: `splits.py` returns `leakage.CheckResult` for `one_split_per_row`, `gap`,
  `heldout_isolated` and `both_classes`. Any failure raises `InputError` before the table or report
  is written.
- **Rationale**: FR-009; one result type across the project.

## R7. Stale feature table

- **Decision**: Compare `activity_days`, `horizon_days` and `feature_columns` in
  `reports/feature_report.json` with the current config; on mismatch stop with
  "features were built with different windows: run 'churn build' again".
- **Rationale**: FR-014. The report already records these fields, so no new state is needed.

## R8. Model inputs

- **Decision**: `load_partitions(con, settings)` joins `features` to `splits` and returns
  `Partitions(train, validation, test, heldout_test, columns)` with every frame imputed by an
  `Imputer` fitted on `train` only, plus the fitted imputer for the record.
- **Rationale**: FR-011, FR-012, constitution Principle I (imputation fit on training rows) and IV
  (same rows and columns for every model).
- **Alternatives**: Each model imputes itself (drift between models).

## R9. Performance

- **Decision**: Split assignment works on the distinct cutoff list and one pandas merge on about
  112,000 rows; expected well under 10 seconds (SC-008 budget 1 minute).
