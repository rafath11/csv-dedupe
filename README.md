# csv-dedupe

**The problem:** every CMDB and asset export has duplicates in it. The same row
exported twice, or the same asset appearing twice with slightly different field
values. Downstream, that means double-counted licenses, phantom devices, and
reports nobody trusts.

**The fix:** `csv-dedupe` scans a CSV export, reports exactly what's duplicated,
and (optionally) writes a cleaned file — with exit codes designed for CI and
cron, so duplicate drift fails loudly instead of silently.

## Quick start

```bash
# Report exact duplicate rows
python3 csv_dedupe.py sample_assets.csv

# Report duplicate assets by serial number, even if other fields differ
python3 csv_dedupe.py export.csv --key serial_number

# Write export.clean.csv, keeping the last copy of each duplicate
python3 csv_dedupe.py export.csv --key serial_number --keep last --write-clean
```

Key-mode cleaning refuses to proceed if duplicate keys have conflicting row versions. This prevents
silently discarding a newer or corrected record. Add
`--allow-conflicting-key-clean` only if the selected `--keep` policy is intended:

```bash
python3 csv_dedupe.py export.csv --key serial_number --keep last \
  --write-clean --allow-conflicting-key-clean
```

Example output:

```
File:        sample_assets.csv
Data rows:   5
Match mode:  key (serial_number)
Dup groups:  1
Dup rows:    1

  x2  SN-1002
```

## Two kinds of duplicate, two modes

- **Exact mode (default):** a duplicate means every column is identical — safe to drop the extra copies.
- **Key mode (`--key`):** a duplicate means the key column(s) match, even if the rest of the row differs. That's the dangerous one: two rows for the same serial number with different owners or statuses. The tool reports them; you decide which copy survives with `--keep first|last`.

## Options

| Flag | What it does |
|---|---|
| `--key COL[,COL]` | match on key column(s) instead of the whole-row match |
| `--keep first\|last` | which copy survives in the cleaned file (default: first) |
| `--write-clean` | write `<name>.clean.csv` with duplicates removed |
| `--delimiter` | field delimiter (default: `,`) |
| `--skip-malformed` | exclude rows whose field count differs from the header |
| `--allow-conflicting-key-clean` | permit key-mode cleaning when matching keys contain differing row versions |

## Exit codes (built for CI and cron)

- `0` — no duplicates found
- `1` — duplicates found
- `2` — usage/file error or cleaned output was blocked by conflicting key values

MIT licensed. Python 3.8+, no dependencies.
