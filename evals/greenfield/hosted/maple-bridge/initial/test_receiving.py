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
