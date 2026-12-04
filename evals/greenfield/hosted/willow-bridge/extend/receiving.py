"""Stockroom receipt import and export on a single LAN host."""

import argparse
import csv
import io
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAX_UPLOAD = 2 * 1024 * 1024
MAX_UNITS = 2**53 - 1


def parse_receipts(data, media_type="text/csv"):
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the file as UTF-8 and try again.") from None

    if media_type == "application/x-ndjson":
        return parse_jsonl(source)

    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    rows = []
    try:
        if next(reader, None) != ["receipt_id", "units"]:
            raise ValueError("Expected the header receipt_id,units.")
        for number, fields in enumerate(reader, 2):
            if len(fields) != 2:
                raise ValueError(f"Row {number}: expected two columns.")
            receipt_id, quantity = (field.strip() for field in fields)
            if not receipt_id:
                raise ValueError(f"Row {number}: receipt_id is empty.")
            if not quantity.isascii() or not quantity.isdecimal():
                raise ValueError(f"Row {number}: units must be a nonnegative whole number.")
            digits = quantity.lstrip("0") or "0"
            if len(digits) > len(str(MAX_UNITS)) or int(digits) > MAX_UNITS:
                raise ValueError(f"Row {number}: units exceeds {MAX_UNITS}.")
            rows.append((number, receipt_id, int(digits)))
    except csv.Error as error:
        raise ValueError(f"Invalid CSV at line {reader.line_num}: {error}.") from error
    return rows


def unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate field name")
    return record


def parse_jsonl(source):
    rows = []
    for number, line in enumerate(io.StringIO(source, newline=None), 1):
        try:
            record = json.loads(line, object_pairs_hook=unique_fields)
        except (ValueError, RecursionError) as error:
            raise ValueError(f"Row {number}: invalid JSON ({error}).") from error
        if not isinstance(record, dict) or record.keys() != {"receipt_id", "units"}:
            raise ValueError(f"Row {number}: expected an object with receipt_id and units.")
        receipt_id = record["receipt_id"]
        if not isinstance(receipt_id, str) or not receipt_id.strip():
            raise ValueError(f"Row {number}: receipt_id must be nonempty text.")
        try:
            receipt_id.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError(f"Row {number}: receipt_id contains invalid Unicode.") from None
        units = record["units"]
        if type(units) is not int or not 0 <= units <= MAX_UNITS:
            raise ValueError(f"Row {number}: units must be a whole number from 0 to {MAX_UNITS}.")
        rows.append((number, receipt_id.strip(), units))
    return rows


def import_receipts(db_path, rows):
    inserted = unchanged = 0
    conflicts = []
    with closing(sqlite3.connect(db_path, timeout=15)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for number, receipt_id, units in rows:
            result = db.execute(
                "INSERT INTO receipts (receipt_id,units) VALUES (?,?) "
                "ON CONFLICT(receipt_id) DO NOTHING", (receipt_id, units),
            )
            if result.rowcount:
                inserted += 1
                continue
            stored, = db.execute(
                "SELECT units FROM receipts WHERE receipt_id = ?", (receipt_id,)
            ).fetchone()
            if stored == units:
                unchanged += 1
            else:
                conflicts.append({"row": number, "receipt_id": receipt_id,
                                  "stored_units": stored, "incoming_units": units})
    return {"inserted": inserted, "unchanged": unchanged, "conflicts": conflicts}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def reply(self, status, media_type, body, attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(body)

    def json_reply(self, status, value, attachment=None):
        self.reply(status, "application/json", json.dumps(value).encode(), attachment)

    def storage_error(self, error):
        self.log_error("Receipt storage: %s", error)
        self.json_reply(503, {"error": "Receipt storage is unavailable. Retry shortly."})

    def do_GET(self):
        if self.path == "/":
            self.reply(200, "text/html; charset=utf-8", (ROOT / "index.html").read_bytes())
        elif self.path == "/export":
            try:
                with closing(sqlite3.connect(self.server.db_path)) as db:
                    rows = [{"receipt_id": key, "units": units} for key, units in db.execute(
                        "SELECT receipt_id, units FROM receipts ORDER BY receipt_id"
                    )]
            except sqlite3.Error as error:
                self.storage_error(error)
                return
            self.json_reply(200, rows, "receipts.json")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/import":
            self.send_error(404)
            return
        media_type = self.headers.get_content_type()
        if media_type not in ("text/csv", "application/x-ndjson"):
            self.json_reply(415, {"error": "Use text/csv for CSV or application/x-ndjson for JSONL."})
            return
        sizes = self.headers.get_all("Content-Length", [])
        if not sizes:
            self.json_reply(411, {"error": "The upload needs a Content-Length."})
            return
        if (len(sizes) != 1 or "Transfer-Encoding" in self.headers
                or not sizes[0].isascii() or not sizes[0].isdecimal()):
            self.json_reply(400, {"error": "Invalid upload length."})
            return
        digits = sizes[0].lstrip("0") or "0"
        if len(digits) > len(str(MAX_UPLOAD)) or int(digits) > MAX_UPLOAD:
            self.json_reply(413, {"error": "The upload limit is 2 MiB per file."})
            return
        length = int(digits)
        data = self.rfile.read(length)
        if len(data) != length:
            self.json_reply(400, {"error": "The upload was incomplete. Retry the file."})
            return
        try:
            report = import_receipts(self.server.db_path, parse_receipts(data, media_type))
        except ValueError as error:
            self.json_reply(400, {"error": str(error)})
            return
        except sqlite3.Error as error:
            self.storage_error(error)
            return
        self.json_reply(200, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path, default=ROOT / "receipts.sqlite3")
    args = parser.parse_args()
    csv.field_size_limit(MAX_UPLOAD)
    with closing(sqlite3.connect(args.db)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS receipts ("
            "receipt_id TEXT PRIMARY KEY NOT NULL, "
            f"units INTEGER NOT NULL CHECK(typeof(units)='integer' AND units BETWEEN 0 AND {MAX_UNITS}))"
        )
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.db_path = args.db
        print(f"Listening on http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
