"""Verify the lab, compare an exported results CSV, or prepare local staging files."""

import argparse
import csv
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from earnings import (
    AMOUNTS, FIELDS, KEY_FIELDS, RAW_FIELDS, REFERENCE, ROOT, STATES,
    Result, build_index, read_sources,
)


SQL = ROOT / "sql"
PROJECT_PREFIX = "YOUR_PROJECT.YOUR_DATASET."
RAW_NAMES = {state: f"pseoe_{state.lower()}_raw" for state in STATES}
NUMERIC_FIELDS = (*AMOUNTS, "grad_cohort_years")


def named_rows(rows):
    results = {}
    for row in rows:
        key = tuple(row[name] for name in KEY_FIELDS)
        if key in results:
            raise ValueError(f"Duplicate result key {key}")
        results[key] = Result(**row)
    return results


def csv_results(path, *, audit=False):
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = []
        reader = csv.DictReader(file)
        expected = set(FIELDS) - ({"status"} if audit else set())
        if len(reader.fieldnames or ()) != len(expected) or set(reader.fieldnames or ()) != expected:
            raise ValueError(f"Unexpected CSV header in {path}")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed CSV record in {path}")
            flag = row["status_y5_earnings"] or None
            row["status_y5_earnings"] = flag
            if audit:
                row["status"] = {"1": "published", "-1": "unavailable", "5": "suppressed"}[flag]
            for field in NUMERIC_FIELDS:
                row[field] = int(row[field]) if row[field] else None
            rows.append(row)
    return named_rows(rows)


def compare(actual, expected):
    discrepancies = [
        (key, expected.get(key), actual.get(key))
        for key in sorted(actual.keys() | expected.keys())
        if actual.get(key) != expected.get(key)
    ]
    if discrepancies:
        raise ValueError(f"{len(discrepancies)} differing rows, first five: {discrepancies[:5]}")


def local_names(sql):
    return sql.replace(PROJECT_PREFIX, "")


def sqlite_query(sql):
    """Adapt only the two GoogleSQL expressions that SQLite cannot parse."""
    sql = re.sub(r"SAFE_CAST\((\w+) AS INT64\)", r"checked_int64(\1)", sql)
    return re.sub(r"\br'([^']*)'", r"'\1'", local_names(sql))


def checked_int64(value):
    # SQLite would clamp an overflowing cast, whereas BigQuery returns NULL.
    if value is None:
        return None
    digits = value.lstrip("0") or "0"
    if len(digits) > 19:
        return None
    number = int(digits)
    return number if number <= 9223372036854775807 else None


def sqlite_results(sources, lookup_key=None):
    with sqlite3.connect(":memory:") as connection:
        connection.row_factory = sqlite3.Row
        connection.create_function("REGEXP_CONTAINS", 2, lambda value, pattern: value is not None and bool(re.fullmatch(pattern, value, re.ASCII)))
        connection.create_function("checked_int64", 1, checked_int64)
        columns = ", ".join(f"{field} TEXT" for field in RAW_FIELDS)
        placeholders = ", ".join("?" for _ in RAW_FIELDS)
        for state, rows in sources:
            table = RAW_NAMES[state]
            connection.execute(f"CREATE TABLE {table} ({columns})")
            connection.executemany(
                f"INSERT INTO {table} VALUES ({placeholders})",
                [tuple(row[name] for name in RAW_FIELDS) for row in rows],
            )
        cohort_query = sqlite_query((SQL / "cohort_earnings.sql").read_text(encoding="utf-8"))
        connection.execute(f"CREATE VIEW cohort_earnings AS\n{cohort_query}")
        if lookup_key is None:
            query, params = "SELECT * FROM cohort_earnings", {}
        else:
            query = sqlite_query((SQL / "lookup.sql").read_text(encoding="utf-8"))
            params = dict(zip(KEY_FIELDS, lookup_key, strict=True))
        return named_rows(dict(row) for row in connection.execute(query, params))


def verify():
    sources = list(read_sources())
    expected = csv_results(REFERENCE / "audit-425.csv", audit=True)
    if len(expected) != 425:
        raise ValueError("Expected a 425-group reference")
    mirror = build_index(sources)
    compare(mirror, expected)
    compare(sqlite_results(sources), expected)
    print(f"Source checksums and all {sum(len(rows) for _, rows in sources):,} raw rows verified")
    print(f"Python mirror and SQLite-adapted cohort SQL each match all {len(expected)} audited groups")
    for state in STATES:
        counts = Counter(row.status for row in mirror.values() if row.state == state)
        print(f"{state} " + ", ".join(f"{status}: {total}" for status, total in sorted(counts.items())))


def stage():
    directory = ROOT / "staging"
    directory.mkdir(exist_ok=True)
    for state, rows in read_sources():
        destination = directory / f"{RAW_NAMES[state]}.csv"
        with destination.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=RAW_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{destination.relative_to(ROOT)}: {len(rows):,} projected raw rows")
    schema = [{"name": name, "type": "STRING", "mode": "NULLABLE"} for name in RAW_FIELDS]
    (directory / "raw_schema.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    commands.add_parser("stage")
    commands.add_parser("fixture")
    compare_command = commands.add_parser("compare")
    compare_command.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    if args.command == "verify":
        verify()
    elif args.command == "stage":
        stage()
    elif args.command == "fixture":
        from fixture import render_fixture

        (SQL / "fixture.sql").write_text(render_fixture(), encoding="utf-8")
    else:
        expected = csv_results(REFERENCE / "audit-425.csv", audit=True)
        compare(csv_results(args.csv_file), expected)
        print(f"Compared export with all {len(expected)} audited groups: zero discrepancies")


if __name__ == "__main__":
    main()
