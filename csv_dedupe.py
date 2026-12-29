#!/usr/bin/env python3
"""
csv-dedupe — find and remove duplicate rows in a CSV export.

Built for the messy reality of CMDB / asset / inventory exports:
the same row exported twice, or the same asset appearing twice with
slightly different field values.

Two modes:
  exact (default)  a duplicate means every column is identical.
  key              a duplicate means the key column(s) match, even
                   if the rest of the row differs (--key serial_number).

Exit codes (so it can run in CI / cron and alert on drift):
  0  no duplicates found
  1  duplicates found
  2  usage / file error, or cleaned output blocked by conflicting key values

Zero dependencies. Python 3.8+.
"""

import argparse
import csv
import os
import sys
import tempfile
from collections import OrderedDict


def load_rows(path, delimiter, skip_malformed):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError("file is empty — no header row")

        rows = []
        malformed = []
        for lineno, row in enumerate(reader, start=2):
            if not row or all(cell.strip() == "" for cell in row):
                continue  # blank line, ignore
            if len(row) != len(header):
                malformed.append((lineno, len(row)))
                if skip_malformed:
                    continue
                raise ValueError(
                    "line %d has %d fields, header has %d "
                    "(use --skip-malformed to exclude such rows)"
                    % (lineno, len(row), len(header))
                )
            rows.append(row)
    return header, rows, malformed


def key_indices(header, key_cols):
    idx = []
    for col in key_cols:
        if col not in header:
            raise ValueError(
                "key column %r not in header. Available: %s"
                % (col, ", ".join(header))
            )
        idx.append(header.index(col))
    return idx


def find_duplicates(rows, idx):
    """Group row positions by their key tuple (or full row if idx is None).

    Returns an ordered dict: key -> [positions...], only for keys
    that occur more than once, in first-seen order.
    """
    groups = OrderedDict()
    for pos, row in enumerate(rows):
        key = tuple(row[i] for i in idx) if idx is not None else tuple(row)
        groups.setdefault(key, []).append(pos)
    return OrderedDict((k, v) for k, v in groups.items() if len(v) > 1)


def conflicting_groups(rows, dup_groups, idx):
    """Return duplicate key groups whose complete rows are not identical.

    Exact-mode groups cannot conflict by definition. In key mode, matching
    keys with different non-key values indicate distinct records that would
    be discarded by cleaning, so they need explicit acknowledgement.
    """
    if idx is None:
        return OrderedDict()

    conflicts = OrderedDict()
    for key, positions in dup_groups.items():
        versions = {tuple(rows[pos]) for pos in positions}
        if len(versions) > 1:
            conflicts[key] = positions
    return conflicts


def clean_rows(rows, dup_groups, keep):
    drop = set()
    for positions in dup_groups.values():
        survivors = positions[-1] if keep == "last" else positions[0]
        drop.update(p for p in positions if p != survivors)
    return [row for pos, row in enumerate(rows) if pos not in drop], len(drop)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="csv-dedupe",
        description="Find (and optionally remove) duplicate rows in a CSV file.",
    )
    p.add_argument("file", help="CSV file to check")
    p.add_argument(
        "--key",
        metavar="COL[,COL]",
        help="match duplicates on these column(s) instead of the whole row",
    )
    p.add_argument(
        "--keep",
        choices=["first", "last"],
        default="first",
        help="which copy survives in the cleaned file (default: first)",
    )
    p.add_argument(
        "--write-clean",
        action="store_true",
        help="write <name>.clean.csv with duplicates removed",
    )
    p.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="destination for --write-clean (default: <name>.clean.csv)",
    )
    p.add_argument(
        "--delimiter",
        default=",",
        help="field delimiter (default: ,)",
    )
    p.add_argument(
        "--skip-malformed",
        action="store_true",
        help="exclude rows whose field count differs from the header",
    )
    p.add_argument(
        "--allow-conflicting-key-clean",
        action="store_true",
        help=(
            "allow --write-clean in key mode when rows sharing a key "
            "contain different values"
        ),
    )
    args = p.parse_args(argv)

    if not os.path.isfile(args.file):
        print("error: file not found: %s" % args.file, file=sys.stderr)
        return 2

    try:
        header, rows, malformed = load_rows(
            args.file, args.delimiter, args.skip_malformed
        )
        idx = None
        if args.key:
            idx = key_indices(header, [c.strip() for c in args.key.split(",")])
    except (ValueError, OSError, csv.Error) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    dup_groups = find_duplicates(rows, idx)
    conflicts = conflicting_groups(rows, dup_groups, idx)
    dup_rows = sum(len(v) - 1 for v in dup_groups.values())

    mode = "key (%s)" % args.key if args.key else "exact"
    print("File:        %s" % os.path.basename(args.file))
    print("Data rows:   %d" % len(rows))
    print("Match mode:  %s" % mode)
    print("Dup groups:  %d" % len(dup_groups))
    print("Dup rows:    %d" % dup_rows)
    if malformed:
        print("Malformed:   %d row(s) skipped" % len(malformed))

    if dup_groups:
        print()
        shown = 0
        for key, positions in dup_groups.items():
            if shown >= 10:
                print("  ... and %d more group(s)" % (len(dup_groups) - shown))
                break
            label = " | ".join(key) if idx is not None else " | ".join(key[:4])
            suffix = ""
            if key in conflicts:
                suffix = " [conflicting row versions]"
            print(
                "  x%d  %s%s"
                % (len(positions), label[:100], suffix)
            )
            shown += 1

    if args.write_clean:
        if conflicts and not args.allow_conflicting_key_clean:
            print(
                "error: refusing to write cleaned output: %d duplicate "
                "key group(s) contain conflicting row versions. Review "
                "the conflicts, then rerun with "
                "--allow-conflicting-key-clean if discarding the other "
                "version(s) is intended." % len(conflicts),
                file=sys.stderr,
            )
            return 2

        kept, removed = clean_rows(rows, dup_groups, args.keep)
        if args.output:
            out_path = args.output
        else:
            base, ext = os.path.splitext(args.file)
            out_path = base + ".clean" + (ext or ".csv")

        fd = None
        temp_path = None
        try:
            fd, temp_path = tempfile.mkstemp(
                dir=os.path.dirname(os.path.abspath(out_path))
            )
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
                fd = None
                writer = csv.writer(fh, delimiter=args.delimiter)
                writer.writerow(header)
                writer.writerows(kept)
                fh.flush()
            os.replace(temp_path, out_path)
            temp_path = None
        except OSError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
        print()
        print(
            "Wrote %s (%d rows kept, %d removed, keep=%s)"
            % (out_path, len(kept), removed, args.keep)
        )

    return 1 if dup_groups else 0


if __name__ == "__main__":
    sys.exit(main())
