# Field alignment

The first place a multi-step analysis goes wrong is before any statistics: the column that looks like the
same variable is not the same variable. `field_map.json` exists so that this is a reviewable artefact, not
a silent assumption.

## One canonical form

Every table is rewritten as UTF-8 CSV with `,` and a single header row. The original file is untouched; the
mapping records what it was:

- `encoding` detected among UTF-8-BOM, UTF-8, GB18030, Latin-1 (first that decodes);
- `delimiter` detected from the header line (`,` `\t` `;` `|`);
- `sha256` and `bytes` of the source, so the canonical copy can be traced back.

SQLite is expanded into one CSV per table (every user table, read-only connection); XLSX into one CSV per
sheet. CSV, SQLite and XLSX inputs therefore reach the statistics stage through one code path, which is what
makes "same number on another machine" achievable.

## What is recorded per column

| Field | Rule |
| --- | --- |
| `raw` | header exactly as written, including units and punctuation |
| `canonical` | lower-cased, unit removed, separators unified, CJK kept |
| `unit` | from the trailing `(...)` in the header, normalised through a unit table (`kg/m³` -> `kg/m3`, `°C` -> `degC`) |
| `type` | `numeric` if >= 90 % of the sampled values parse as numbers, `id` if every value is unique, else `text` |
| `sample` | first five values, truncated, so a reader can see what the column really holds |
| `unique_sample`, `missing_sample` | within the first 200 rows |

## Conflicts, and what each one implies

| Kind | Detected when | Why it matters |
| --- | --- | --- |
| `unit_mismatch` | same canonical name in different files, different units | values are not comparable without conversion; the pipeline refuses to average them |
| `type_mismatch` | same canonical name, numeric in one table and text/id in another | joins and means can silently drop rows |
| `duplicate_column` | two headers in one table normalise to the same name | one of them will shadow the other downstream |
| `declared_column_missing` | `case.json` data dictionary names a column no header matches | the task may be asking about something this data does not contain |
| `group_column_missing` | `case.json` declares `group_column` but no header matches | every group statistic would fall back to a guessed grouping |
| `unreadable_table` | a file exists but cannot be parsed | the run states it rather than skipping quietly |
| `xlsx_not_read` | no xlsx reader in the environment | recorded as a gap, not as an empty table |

Declared-column and group-column problems are `WARN`, not `FAIL`: a dictionary is advisory and the analysis
can still be honest about what it did. They are printed in `report.md` section 4 and counted in
`field_map.json.conflicts`.

## Join keys

A column is a key candidate when its sampled values are all unique and its name looks like an identifier
(`id`, `*_id`, `sample`, `subject`). Candidates are listed with the tables they appear in. The join itself is
performed by the cleaning stage, which records the match rate in its own `result.json`; the field map only
tells a reader whether a join is even possible.

## Review checklist

1. `field_map.json.tables` — did every file produce the tables you expected, with the row counts you expect?
2. `conflicts` — empty is good; each entry names the column and the consequence.
3. `fields` — spot-check the `unit` and `type` of the two or three columns the conclusion depends on.
4. `keys` — if two tables were joined, is the key unique in both?

If steps 1-4 look right, the numbers downstream are worth reading. If not, fix the input, not the report.
