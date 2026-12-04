import concurrent.futures
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import time
import urllib.error
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parent


class ReceivingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.sqlite3"
        self.start()

    def start(self):
        self.service = subprocess.Popen(
            [sys.executable, str(ROOT / "receiving.py"), "--port", "0", "--db", str(self.db)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        self.addCleanup(self.stop, self.service)
        self.url = self.service.stdout.readline().strip()
        self.assertTrue(self.url.startswith("http://"), self.url)

    @staticmethod
    def stop(service):
        if service.poll() is None:
            service.terminate()
        service.wait(timeout=10)
        service.stdout.close()

    def request(self, path, data=None, content_type="text/csv"):
        request = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": content_type})
        try:
            response = urllib.request.urlopen(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.read()

    def upload(self, data, content_type="text/csv"):
        status, body = self.request("/import", data, content_type)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def export(self):
        status, body = self.request("/export")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_sample_retry_after_restart(self):
        self.assertEqual(self.export(), [])
        data = (ROOT / "receipts.csv").read_bytes()
        self.assertEqual(self.upload(data)["inserted"], 2)
        self.stop(self.service)
        self.start()
        self.assertEqual(self.upload(data), {"inserted": 0, "unchanged": 2, "conflicts": []})
        self.assertEqual(self.export(), [{"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3}])

    def test_supplier_retry_after_restart(self):
        self.upload((ROOT / "receipts.csv").read_bytes())
        data = (ROOT / "arrivals.jsonl").read_bytes()
        media = "application/x-ndjson"
        self.assertEqual(self.upload(data, media), {"inserted": 1, "unchanged": 1, "conflicts": []})
        self.stop(self.service)
        self.start()
        self.assertEqual(self.upload(data, media), {"inserted": 0, "unchanged": 2, "conflicts": []})
        self.assertEqual(self.export(), [{"receipt_id": key, "units": units}
                                        for key, units in [("R-17", 3), ("R-29", 3), ("R-41", 7)]])

    def test_jsonl_conflict_line(self):
        data = b'{"receipt_id":" 001 ","units":0}\r\n\r\n{"receipt_id":"001","units":7}'
        report = self.upload(data, "application/x-ndjson")
        self.assertEqual(report, {"inserted": 1, "unchanged": 0, "conflicts": [
            {"line": 3, "receipt_id": "001", "stored": 0, "submitted": 7}
        ]})
        self.assertEqual(self.export(), [{"receipt_id": "001", "units": 0}])

    def test_invalid_jsonl_is_atomic(self):
        for bad in [b"null", b"{}", b"[", b'{"receipt_id":1,"units":2}',
                    b'{"receipt_id":" ","units":0}', b'{"receipt_id":"X","units":true}',
                    b'{"receipt_id":"X","units":"1"}', b'{"receipt_id":"X","units":2.5}',
                    b'{"receipt_id":"X","units":-1}', b'{"receipt_id":"X","units":9007199254740992}']:
            with self.subTest(bad=bad):
                status, body = self.request("/import", b'{"receipt_id":"good","units":1}\n' + bad,
                                            "application/x-ndjson")
                self.assertEqual(status, 400, body)
                self.assertIn("line 2", json.loads(body)["error"].lower())
                self.assertEqual(self.export(), [])

    def test_lost_confirmation(self):
        data = b"receipt_id,units\nR-1,12\n"
        url = urllib.parse.urlsplit(self.url)
        with socket.create_connection((url.hostname, url.port), timeout=5) as connection:
            headers = (f"POST /import HTTP/1.0\r\nContent-Type: text/csv\r\n"
                       f"Content-Length: {len(data)}\r\n\r\n")
            connection.sendall(headers.encode() + data)
        deadline = time.monotonic() + 5
        while not self.export():
            self.assertLess(time.monotonic(), deadline, "Disconnected import never committed")
            time.sleep(0.01)
        self.assertEqual(self.upload(data), {"inserted": 0, "unchanged": 1, "conflicts": []})
        self.assertEqual(self.export(), [{"receipt_id": "R-1", "units": 12}])

    def test_concurrent_overlap(self):
        barrier = threading.Barrier(2)

        def submit(n):
            barrier.wait(timeout=5)
            return self.upload(f"receipt_id,units\nshared,{n}\nunique-{n},4\nsame,2\n".encode())

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            reports = list(pool.map(submit, [1, 2]))
        saved = {row["receipt_id"]: row["units"] for row in self.export()}
        winner = saved["shared"]
        self.assertIn(winner, [1, 2])
        self.assertEqual(saved, {"same": 2, "shared": winner, "unique-1": 4, "unique-2": 4})
        self.assertEqual(sum(r["inserted"] for r in reports), 4)
        self.assertEqual(sum(r["unchanged"] for r in reports), 1)
        self.assertEqual(reports[2 - winner]["conflicts"], [
            {"line": 2, "receipt_id": "shared", "stored": winner, "submitted": 3 - winner}
        ])

    def test_invalid_file_saves_nothing(self):
        for bad in [b"-1", b"2.5", b"3,extra", b"", b"NaN", b"9" * 90, b'"5']:
            status, body = self.request("/import", b"receipt_id,units\ngood,1\nbad," + bad)
            self.assertEqual(status, 400, body)
            self.assertIn("3", json.loads(body)["error"])
            self.assertEqual(self.export(), [])
        self.assertEqual(self.request("/import", b"id,units\nA,2")[0], 400)

    def test_repeated_ids_within_file(self):
        report = self.upload(b'\xef\xbb\xbfreceipt_id,units\r\n"000,4",0\r\n"000,4",0\r\n"000,4",9\r\n')
        self.assertEqual(report, {"inserted": 1, "unchanged": 1, "conflicts": [
            {"line": 4, "receipt_id": "000,4", "stored": 0, "submitted": 9}
        ]})
        self.assertEqual(self.export(), [{"receipt_id": "000,4", "units": 0}])

    def test_page_and_import_content_type(self):
        status, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b'type="file"', body)
        self.assertIn(b'href="/export"', body)
        self.assertEqual(self.request("/import", b"receipt_id,units\nX,2", "text/plain")[0], 415)


if __name__ == "__main__":
    unittest.main()
