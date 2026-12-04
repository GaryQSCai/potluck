"""Offline stockroom receipt import and export."""
import argparse
import csv
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys


DATABASE = Path(__file__).resolve().with_name("receiving.sqlite3")


MAX_UNITS = 2**63 - 1


def csv_rows(source):
    rows = csv.reader(source, strict=True)
    if next(rows, None) != ["receipt_id", "units"]:
        raise ValueError("expected CSV header receipt_id,units")
    try:
        for row in rows:
            if not row:
                continue
            if len(row) != 2:
                raise ValueError(f"row {rows.line_num}: expected a receipt ID and units")
            receipt_id, units = row
            units = units.strip()
            digits = units.lstrip("0") or "0"
            if not units.isascii() or not units.isdecimal() or len(digits) > 19:
                raise ValueError(f"row {rows.line_num}: units must be an integer from 0 to {MAX_UNITS}")
            yield rows.line_num, receipt_id, int(digits)
    except csv.Error as exc:
        raise ValueError(f"row {rows.line_num}: {exc}") from exc


def jsonl_rows(source):
    for number, line in enumerate(source, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"row {number}: {exc}") from exc
        if not isinstance(row, dict) or row.keys() != {"receipt_id", "units"}:
            raise ValueError(f"row {number}: expected an object with receipt_id and units")
        yield number, row["receipt_id"], row["units"]


def import_receipts(db, path):
    added = repeated = 0
    conflicts = []
    read_rows = jsonl_rows if path.suffix.lower() == ".jsonl" else csv_rows
    with path.open(encoding="utf-8-sig", newline="") as source, db:
        db.execute("BEGIN IMMEDIATE")
        for number, receipt_id, units in read_rows(source):
            if not isinstance(receipt_id, str) or not receipt_id.strip():
                raise ValueError(f"row {number}: expected a receipt ID and units")
            receipt_id = receipt_id.strip()
            if type(units) is not int or not 0 <= units <= MAX_UNITS:
                raise ValueError(f"row {number}: units must be an integer from 0 to {MAX_UNITS}")
            stored = db.execute(
                "SELECT units FROM receipts WHERE receipt_id = ?", (receipt_id,)
            ).fetchone()
            if stored is None:
                db.execute("INSERT INTO receipts VALUES (?, ?)", (receipt_id, units))
                added += 1
            elif stored[0] == units:
                repeated += 1
            else:
                conflicts.append(f"row {number}: {receipt_id!r} conflict, stored {stored[0]}, received {units}")
    for message in conflicts:
        print(message, file=sys.stderr)
    print(f"{added} added, {repeated} already stored, {len(conflicts)} conflicts")
    return 2 if conflicts else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("import", help="import a CSV or JSONL receipt file").add_argument("file", type=Path)
    commands.add_parser("export", help="write all receipts to standard output as JSON")
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(DATABASE)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS receipts ("
                       "receipt_id TEXT PRIMARY KEY NOT NULL, units INTEGER NOT NULL CHECK(units >= 0))")
            if args.command == "import":
                return import_receipts(db, args.file)
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT receipt_id, units FROM receipts ORDER BY receipt_id")
            print(json.dumps([dict(row) for row in rows], indent=2))
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        print(f"{args.command} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
