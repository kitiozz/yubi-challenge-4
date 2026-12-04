import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.auditor import audit_records
from yubi_voice_safety.cli import read_jsonl


class JsonlInputTests(unittest.TestCase):
    def test_invalid_json_is_counted_and_later_rows_continue(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_text('{"call_id":"ok","transcript":"Hello"}\n{bad json}\n', encoding="utf-8")
            errors = []
            report = audit_records(read_jsonl(path, errors))

        self.assertEqual(1, len(errors))
        self.assertEqual(2, report["summary"]["rows_received"])
        self.assertEqual(1, report["summary"]["audited"])
        self.assertEqual(1, report["summary"]["malformed_or_duplicate"])


if __name__ == "__main__":
    unittest.main()
