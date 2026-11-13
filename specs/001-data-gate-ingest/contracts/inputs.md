# Contract: Inputs

## Raw event file (CSV or Parquet)

Required columns: `player_id`, `event_time`, `event_type`. Optional: `duration_s`, `outcome`.
Extra columns are never read into the store. Column names are case-sensitive.

CSV: UTF-8, header row, ISO 8601 timestamps (`2026-03-01T14:05:00Z` or with offset
`+02:00`; no offset means `ingest.naive_timezone`). Parquet: timestamp or ISO string columns.

Never present in raw data used by this project: names, emails, chat text. If such columns exist they
are ignored and not copied to the store.

## Simulator output

Same format as above, at `data/simulated/events.csv`, with synthetic `player_id` values (prefix
`sim_`). Deterministic for a given config and `seeds[0]`.

## DATA.md licence record

The file MUST contain this section; the gate parses the four lines beneath the heading:

```markdown
## Licence record

Source: <name of dataset or API>
Terms link: <URL to the terms or licence>
Date read: <YYYY-MM-DD>
Allowed use: <what the terms permit: collection, storage, publication of aggregates>
```

A value that is empty, `TBD`, `TODO` or still in angle brackets counts as missing. Additional
sections (sampling method, bias, collection dates, `Data origin: real | simulated`) are free text.
