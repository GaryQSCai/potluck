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
