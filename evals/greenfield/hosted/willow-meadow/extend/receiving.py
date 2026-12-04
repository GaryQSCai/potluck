"""Stockroom receiving service. Run with python3 receiving.py --help."""

import argparse
from contextlib import closing
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 2 * 1024 * 1024
MAX_UNITS = (1 << 53) - 1  # Exact in both SQLite and browser JSON consumers.


def receipt_key(value, line):
    receipt_id = value.strip() if isinstance(value, str) else ""
    if not receipt_id or not receipt_id.isprintable():
        raise ValueError(f"Line {line} needs a printable receipt ID.")
    return receipt_id


def parse_receipts(data, media="text/csv"):
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the file as UTF-8 and try again.") from None
    if media == "application/x-ndjson":
        return parse_jsonl(source)
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    rows = []
    try:
        if next(reader, None) != ["receipt_id", "units"]:
            raise ValueError("Expected the header receipt_id,units.")
        for fields in reader:
            if not fields:
                continue
            if len(fields) != 2:
                raise ValueError(f"Line {reader.line_num} must have two fields.")
            receipt_id = receipt_key(fields[0], reader.line_num)
            units = fields[1].strip()
            digits = units.lstrip("0") or "0"
            if (not units.isascii() or not units.isdecimal() or len(digits) > 16
                    or int(digits) > MAX_UNITS):
                raise ValueError(f"Line {reader.line_num} needs whole units from 0 to {MAX_UNITS}.")
            rows.append((reader.line_num, receipt_id, int(digits)))
    except csv.Error as error:
        raise ValueError(f"CSV error on line {reader.line_num}: {error}.") from None
    return rows


def parse_jsonl(source):
    rows = []
    for line, record in enumerate(io.StringIO(source, newline=None), start=1):
        if not record.strip():
            continue
        try:
            obj = json.loads(record)
        except (ValueError, RecursionError):
            raise ValueError(f"Invalid JSON on line {line}.") from None
        if not isinstance(obj, dict) or obj.keys() != {"receipt_id", "units"}:
            raise ValueError(f"Line {line} must be an object with receipt_id and units.")
        receipt_id = receipt_key(obj["receipt_id"], line)
        units = obj["units"]
        if type(units) is not int or not 0 <= units <= MAX_UNITS:
            raise ValueError(f"Line {line} needs whole units from 0 to {MAX_UNITS}.")
        rows.append((line, receipt_id, units))
    return rows


def store_receipts(db, rows):
    inserted = unchanged = 0
    conflicts = []
    with closing(sqlite3.connect(db, timeout=15)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for line, receipt_id, units in rows:
            result = conn.execute(
                "INSERT INTO receipts(receipt_id, units) VALUES (?, ?) "
                "ON CONFLICT(receipt_id) DO NOTHING", (receipt_id, units)
            )
            if result.rowcount:
                inserted += 1
                continue
            stored, = conn.execute(
                "SELECT units FROM receipts WHERE receipt_id = ?", (receipt_id,)
            ).fetchone()
            if stored == units:
                unchanged += 1
            else:
                conflicts.append(dict(line=line, receipt_id=receipt_id, stored=stored, submitted=units))
    return dict(inserted=inserted, unchanged=unchanged, conflicts=conflicts)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, media="application/json", download=False):
        body = json.dumps(payload).encode() if media == "application/json" else payload
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="receipts.json"')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(200, self.server.page, "text/html; charset=utf-8")
        elif self.path == "/export":
            try:
                with closing(sqlite3.connect(self.server.db, timeout=15)) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = [dict(row) for row in conn.execute(
                        "SELECT receipt_id, units FROM receipts ORDER BY receipt_id"
                    )]
            except sqlite3.Error as error:
                self.database_error(error)
                return
            self.reply(200, rows, download=True)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/import":
            self.send_error(404)
            return
        media = self.headers.get_content_type()
        if media not in ("text/csv", "application/x-ndjson"):
            self.reply(415, {"error": "Send the file as text/csv or application/x-ndjson."})
            return
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal():
            self.reply(411, {"error": "A file body with a known length is required."})
            return
        if len(length) > 10 or int(length) > MAX_BYTES:
            self.reply(413, {"error": "Split the upload into files of at most 2 MiB each."})
            return
        raw = self.rfile.read(int(length))
        if len(raw) != int(length):
            self.reply(400, {"error": "Incomplete upload. Retry the same file."})
            return
        try:
            rows = parse_receipts(raw, media)
            report = store_receipts(self.server.db, rows)
        except ValueError as error:
            self.reply(400, {"error": str(error)})
            return
        except sqlite3.Error as error:
            self.database_error(error)
            return
        self.reply(200, report)

    def database_error(self, error):
        self.log_error("Database operation failed: %s", error)
        self.reply(503, {"error": "Storage is unavailable. Retry or contact the maintainer."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--db", type=Path, default=ROOT / "receiving.sqlite3")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS receipts (receipt_id TEXT PRIMARY KEY NOT NULL, "
                     "units INTEGER NOT NULL CHECK(typeof(units)='integer' AND units >= 0))")
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.db = args.db
        server.page = (ROOT / "receiving.html").read_bytes()
        print(f"http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
