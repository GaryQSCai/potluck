import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


class ClerkWorkflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, self.folder / "receiving.py", *args],
                              cwd=ROOT, text=True, capture_output=True)

    def install(self):
        shutil.copy(ROOT / "receiving.py", self.folder)

    def exported(self):
        result = self.run_cli("export")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_retry_and_conflict_across_files(self):
        self.install()
        self.assertEqual(self.exported(), [])
        source = ROOT / "receipts.csv"
        self.assertEqual(self.run_cli("import", source).returncode, 0)
        retry = self.run_cli("import", source)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIn("2 already stored", retry.stdout)
        other = self.folder / "other.csv"
        other.write_text("receipt_id,units\nR-17,99\nR-42,5\nR-42,5\n")
        conflict = self.run_cli("import", other)
        self.assertEqual(conflict.returncode, 1)
        self.assertIn("R-17", conflict.stderr)
        self.assertIn("stored 3", conflict.stderr)
        self.assertIn("incoming 99", conflict.stderr)
        self.assertEqual(self.exported(), [
            {"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3},
            {"receipt_id": "R-42", "units": 5}])

    def test_invalid_file_rolls_back(self):
        self.install()
        source = self.folder / "bad.csv"
        source.write_text("receipt_id,units\n001,4\n002,1.5\n")
        result = self.run_cli("import", source)
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 3", result.stderr)
        self.assertEqual(self.exported(), [])

    def test_supplier_overlap_retry_and_export(self):
        self.install()
        for source, counts in [
            ("receipts.csv", "2 added, 0 already stored, 0 conflicts."),
            ("arrivals.jsonl", "1 added, 1 already stored, 0 conflicts."),
            ("arrivals.jsonl", "0 added, 2 already stored, 0 conflicts."),
        ]:
            result = self.run_cli("import", ROOT / source)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), counts)
        self.assertEqual(self.exported(), [
            {"receipt_id": "R-17", "units": 3}, {"receipt_id": "R-29", "units": 3},
            {"receipt_id": "R-41", "units": 7}])

    def test_supplier_conflict_on_retry(self):
        self.install()
        source = self.folder / "other.jsonl"
        source.write_text('{"receipt_id":" 001 ","units":0}\n\n'
                          '{"receipt_id":"001","units":1}\n')
        for counts in ["1 added, 0 already stored", "0 added, 1 already stored"]:
            result = self.run_cli("import", source)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stdout.strip(), counts + ", 1 conflicts.")
            self.assertIn("line 3, '001': kept stored 0, incoming 1", result.stderr)
        self.assertEqual(self.exported(), [{"receipt_id": "001", "units": 0}])

    def test_invalid_supplier_line_rolls_back(self):
        self.install()
        source = self.folder / "bad.jsonl"
        for invalid in ['{', '[]', '{}', '{"receipt_id":1,"units":2}',
                        '{"receipt_id":"B","units":true}', '{"receipt_id":"B","units":1.5}',
                        '{"receipt_id":"B","units":9223372036854775808}']:
            with self.subTest(invalid=invalid):
                source.write_text('{"receipt_id":"A","units":1}\n' + invalid)
                result = self.run_cli("import", source)
                self.assertEqual(result.returncode, 2)
                self.assertIn("line 2", result.stderr)
                self.assertEqual(self.exported(), [])
