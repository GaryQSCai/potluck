"""Import stockroom receipts or export the local ledger as JSON."""

import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import sqlite3
import sys


DATABASE = Path(__file__).resolve().with_name("receipts.sqlite3")


def csv_rows(source):
    reader = csv.reader(source, strict=True)
    header = next(reader, [])
    if sorted(header) != ["receipt_id", "units"]:
        raise ValueError("expected CSV columns receipt_id and units")
    id_column = header.index("receipt_id")
    units_column = header.index("units")
    for row in reader:
        if not row:
            continue
        if len(row) != 2:
            raise ValueError(f"line {reader.line_num} needs a receipt ID and units")
        yield reader.line_num, row[id_column], row[units_column]


def jsonl_rows(source):
    for line_num, line in enumerate(source, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as error:
            raise ValueError(f"line {line_num}: {error}") from error
        if not isinstance(row, dict) or row.keys() != {"receipt_id", "units"}:
            raise ValueError(f"line {line_num} needs a receipt ID and units")
        yield line_num, row["receipt_id"], row["units"]


def import_file(db, path):
    added = matched = 0
    conflicts = []
    read_rows = jsonl_rows if path.suffix.lower() == ".jsonl" else csv_rows
    with path.open(encoding="utf-8-sig", newline="") as source, db:
        db.execute("BEGIN IMMEDIATE")
        for line_num, receipt_id, quantity in read_rows(source):
            if not isinstance(receipt_id, str) or not receipt_id.strip():
                raise ValueError(f"line {line_num} needs a receipt ID and units")
            receipt_id = receipt_id.strip()
            quantity = str(quantity).strip()
            if not quantity.isascii() or not quantity.isdecimal():
                raise ValueError(f"line {line_num} needs nonnegative whole units")
            digits = quantity.lstrip("0") or "0"
            if len(digits) > 19 or int(digits) > 2**63 - 1:
                raise ValueError(f"line {line_num} exceeds the units limit")
            units = int(digits)
            stored = db.execute("SELECT units FROM receipts WHERE receipt_id = ?",
                                (receipt_id,)).fetchone()
            if stored is None:
                db.execute("INSERT INTO receipts (receipt_id, units) VALUES (?, ?)",
                           (receipt_id, units))
                added += 1
            elif stored[0] == units:
                matched += 1
            else:
                conflicts.append(f"line {line_num}, {receipt_id!r}: "
                                 f"kept stored {stored[0]}, incoming {units}")
    for message in conflicts:
        print(message, file=sys.stderr)
    print(f"{added} added, {matched} already stored, {len(conflicts)} conflicts.")
    return int(bool(conflicts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("import", help="receive deliveries from CSV or JSONL").add_argument(
        "input_file", type=Path)
    commands.add_parser("export", help="write all stored receipts to standard output")
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(DATABASE)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS receipts "
                       "(receipt_id TEXT PRIMARY KEY NOT NULL, units INTEGER NOT NULL)")
            if args.command == "import":
                return import_file(db, args.input_file)
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT receipt_id, units FROM receipts ORDER BY receipt_id")
            print(json.dumps([dict(row) for row in rows], indent=2))
    except (ValueError, OSError, csv.Error, sqlite3.Error) as error:
        print(f"{args.command} failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
