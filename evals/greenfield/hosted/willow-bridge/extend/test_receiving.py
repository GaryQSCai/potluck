import concurrent.futures
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HEADER = b"receipt_id,units\n"


class ReceivingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.sqlite3"
        self.start()

    def start(self):
        self.server = subprocess.Popen([
            sys.executable, str(ROOT / "receiving.py"), "--port", "0",
            "--db", str(self.db),
        ], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        address = self.server.stdout.readline().strip()
        self.assertTrue(address.startswith("Listening on http://"), address)
        self.port = int(address.rsplit(":", 1)[1])

    def stop(self):
        self.server.terminate()
        self.server.wait(timeout=5)
        self.server.stdout.close()

    def request(self, path, body=None, media_type="text/csv"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET" if body is None else "POST", path, body,
                         {"Content-Type": media_type})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_sample_retry_and_restart(self):
        sample = (ROOT / "receipts.csv").read_bytes()
        self.assertEqual(self.request("/import", sample),
                         (200, {"inserted": 2, "unchanged": 0, "conflicts": []}))
        self.stop()
        self.start()
        self.assertEqual(self.request("/import", sample),
                         (200, {"inserted": 0, "unchanged": 2, "conflicts": []}))
        self.assertEqual(self.request("/export"), (200, [
            {"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3}]))

    def test_lost_confirmation(self):
        sample = (ROOT / "receipts.csv").read_bytes()
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as conn:
            conn.sendall(b"POST /import HTTP/1.0\r\nContent-Type: text/csv\r\n"
                         + f"Content-Length: {len(sample)}\r\n\r\n".encode() + sample)
            # Discard the connection before reading any confirmation.
        status, report = self.request("/import", sample)
        self.assertEqual(status, 200)
        self.assertEqual(report["inserted"] + report["unchanged"], 2)
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(self.request("/export")[1], [
            {"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3}])

    def test_invalid_file_is_atomic(self):
        for bad in [b"X,-1", b"X,1.5", b",2", b"X,2,3", b"X,9007199254740992",
                    b'X,"unterminated', b"X,\xff"]:
            with self.subTest(bad=bad):
                self.assertEqual(self.request("/import", HEADER + b"valid,1\n" + bad)[0], 400)
                self.assertEqual(self.request("/export"), (200, []))

    def test_duplicates_within_file(self):
        status, result = self.request("/import", HEADER + b'"A,B",0\n"A,B",0\n"A,B",4')
        self.assertEqual((status, result), (200, {"inserted": 1, "unchanged": 1,
            "conflicts": [{"row": 4, "receipt_id": "A,B", "stored_units": 0,
                           "incoming_units": 4}]}))

    def test_concurrent_overlap(self):
        barrier = threading.Barrier(2)

        def submit(i):
            barrier.wait(timeout=5)
            return self.request("/import", HEADER + f"same,3\nconflict,{i}\nunique{i},5".encode())

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, (1, 2)))
        self.assertEqual([status for status, _ in results], [200, 200])
        reports = [report for _, report in results]
        self.assertEqual(sum(r["inserted"] for r in reports), 4)
        self.assertEqual(sum(r["unchanged"] for r in reports), 1)
        conflicts = [c for r in reports for c in r["conflicts"]]
        self.assertEqual(len(conflicts), 1)
        rows = self.request("/export")[1]
        winner = next(i for i,r in enumerate(reports, 1) if r["inserted"] == 3)
        self.assertEqual(conflicts[0], {"row": 3, "receipt_id": "conflict",
                         "stored_units": winner, "incoming_units": 3-winner})
        self.assertEqual({r["receipt_id"]: r["units"] for r in rows},
                         {"same": 3, "conflict": winner, "unique1": 5, "unique2": 5})

    def test_supplier_overlap_restart_and_retry(self):
        self.request("/import", (ROOT / "receipts.csv").read_bytes())
        sample = (ROOT / "arrivals.jsonl").read_bytes()
        def upload(data):
            return self.request("/import", data, "application/x-ndjson")
        self.assertEqual(upload(sample), (200, {"inserted": 1, "unchanged": 1, "conflicts": []}))
        self.stop()
        self.start()
        self.assertEqual(upload(sample), (200, {"inserted": 0, "unchanged": 2, "conflicts": []}))
        conflict = b'{"receipt_id":" R-29 ","units":4}\n'
        self.assertEqual(upload(conflict), (200, {"inserted": 0, "unchanged": 0,
            "conflicts": [{"row": 1, "receipt_id": "R-29", "stored_units": 3, "incoming_units": 4}]}))
        self.assertEqual(self.request("/export"), (200, [
            {"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3},
            {"receipt_id": "R-41", "units": 7}]))

    def test_invalid_jsonl_is_atomic(self):
        first = b'{"receipt_id":"valid","units":1}\n'
        for bad in [b'[]', b'{', b'{}', b'{"receipt_id":"A","units":true}',
                    b'{"receipt_id":"A","units":2.5}', b'{"receipt_id":"A","units":-1}',
                    b'{"receipt_id":"A","units":9007199254740992}', b'{"receipt_id":"","units":0}']:
            with self.subTest(bad=bad):
                status, report = self.request("/import", first + bad, "application/x-ndjson")
                self.assertEqual(status, 400)
                self.assertIn("2", report["error"])
                self.assertEqual(self.request("/export"), (200, []))
