import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


class ReceivingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        shutil.copy(ROOT / "receiving.py", self.folder)
        shutil.copy(ROOT / "receipts.csv", self.folder)

    def cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, self.folder / "receiving.py", *args],
            cwd=self.folder, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def records(self):
        return json.loads(self.cli("export").stdout)

    def test_retry_and_conflicts_across_files(self):
        self.assertEqual(self.records(), [])
        self.cli("import", "receipts.csv")
        retry = self.cli("import", "receipts.csv")
        self.assertIn("2 already stored", retry.stdout)
        (self.folder / "next.csv").write_text(
            "receipt_id,units\nR-17,9\nR-30,4\nR-30,4\nR-30,8\n"
        )
        conflict = self.cli("import", "next.csv", status=2)
        for message in ("R-17", "stored 3", "received 9", "R-30", "stored 4", "received 8"):
            self.assertIn(message, conflict.stderr)
        expected = [{"receipt_id": key, "units": units}
                    for key, units in [("R-17", 3), ("R-29", 3), ("R-30", 4)]]
        self.assertEqual(self.records(), expected)
        self.cli("import", "next.csv", status=2)
        self.assertEqual(self.records(), expected)

    def test_invalid_file_rolls_back(self):
        for bad in ("X,-1", "X,1.5", ",2", "X,3,extra", 'X,"3', "X,9223372036854775808"):
            with self.subTest(bad=bad):
                (self.folder / "bad.csv").write_text("receipt_id,units\nOK,4\n" + bad)
                result = self.cli("import", "bad.csv", status=1)
                self.assertIn("row 3", result.stderr)
                self.assertEqual(self.records(), [])

    def test_supplier_file_after_csv_and_renamed_retry(self):
        self.cli("import", "receipts.csv")
        for name, counts in [("arrivals.jsonl", "1 added, 1 already stored"),
                             ("redelivery.jsonl", "0 added, 2 already stored")]:
            shutil.copy(ROOT / "arrivals.jsonl", self.folder / name)
            self.assertEqual(self.cli("import", name).stdout.strip(), counts + ", 0 conflicts")
        self.assertEqual(self.records(), [{"receipt_id": key, "units": units}
                         for key, units in [("R-17", 3), ("R-29", 3), ("R-41", 7)]])

    def test_jsonl_conflicts_commit_other_receipts(self):
        self.cli("import", "receipts.csv")
        (self.folder / "next.jsonl").write_text(
            '{"receipt_id":" R-17 ","units":9}\n\n{"units":0,"receipt_id":"001"}\n'
            '{"receipt_id":"001","units":4}\n')
        for counts in ("1 added, 0 already stored", "0 added, 1 already stored"):
            result = self.cli("import", "next.jsonl", status=2)
            self.assertIn(counts + ", 2 conflicts", result.stdout)
            self.assertIn("row 1: 'R-17' conflict, stored 3, received 9", result.stderr)
            self.assertIn("row 4: '001' conflict, stored 0, received 4", result.stderr)
        self.assertEqual(self.records()[0], {"receipt_id": "001", "units": 0})

    def test_invalid_jsonl_rolls_back(self):
        for bad in ('{', '[]', '{}', '{"receipt_id":"X","units":1,"extra":2}',
                    '{"receipt_id":" ","units":0}', '{"receipt_id":1,"units":2}',
                    *('{"receipt_id":"X","units":' + value + '}' for value in
                      ('true', '1.5', '-1', '9223372036854775808', '"3"'))):
            with self.subTest(bad=bad):
                (self.folder / "bad.jsonl").write_text('{"receipt_id":"OK","units":4}\n' + bad)
                result = self.cli("import", "bad.jsonl", status=1)
                self.assertIn("row 2", result.stderr)
                self.assertEqual(self.records(), [])
