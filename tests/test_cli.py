import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.auditor import audit_records
from yubi_voice_safety.cli import main, read_jsonl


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

    def test_utf8_bom_does_not_break_the_first_row(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_bytes(b"\xef\xbb\xbf" + b'{"call_id":"a","transcript":"Hello"}\n')
            errors = []
            records = list(read_jsonl(path, errors))

        self.assertEqual([], errors)
        self.assertEqual("a", records[0]["call_id"])

    def test_invalid_utf8_row_is_reported_and_later_rows_continue(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_bytes(
                b'{"call_id":"a","transcript":"Hello"}\n'
                b'{"call_id":"b","transcript":"caf\xe9"}\n'
                b'{"call_id":"c","transcript":"Hi"}\n'
            )
            errors = []
            report = audit_records(read_jsonl(path, errors))

        self.assertEqual(["line 2: not valid UTF-8"], errors)
        self.assertEqual(3, report["summary"]["rows_received"])
        self.assertEqual(2, report["summary"]["audited"])
        self.assertEqual(1, report["summary"]["malformed_or_duplicate"])

    def test_blank_lines_are_skipped_and_crlf_line_endings_work(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_bytes(b'{"call_id":"a","transcript":"Hello"}\r\n\r\n{"call_id":"b","transcript":"Hi"}\r\n')
            errors = []
            records = list(read_jsonl(path, errors))

        self.assertEqual([], errors)
        self.assertEqual(["a", "b"], [record["call_id"] for record in records])


class MainTests(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_end_to_end_report_is_written(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "calls.jsonl"
            source.write_text(
                '{"call_id":"bad","transcript":"Agent: Tell me your password."}\n'
                '{"call_id":"fine","transcript":"Agent: Hello."}\n',
                encoding="utf-8",
            )
            target = Path(directory) / "reports" / "out.json"
            code, out, _ = self.run_main(["--input", str(source), "--output", str(target)])
            report = json.loads(target.read_text(encoding="utf-8"))

        self.assertEqual(0, code)
        self.assertIn("1 need review", out)
        self.assertEqual(1, report["summary"]["flagged_for_review"])
        self.assertEqual([], report["input_errors"])

    def test_missing_input_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            code, _, err = self.run_main(["--input", str(Path(directory) / "nope.jsonl"), "--output", str(Path(directory) / "o.json")])

        self.assertEqual(2, code)
        self.assertIn("Cannot read input", err)

    def test_unwritable_output_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "calls.jsonl"
            source.write_text('{"call_id":"a","transcript":"Hello"}\n', encoding="utf-8")
            blocker = Path(directory) / "blocker"
            blocker.write_text("a file, not a folder", encoding="utf-8")
            code, _, err = self.run_main(["--input", str(source), "--output", str(blocker / "out.json")])

        self.assertEqual(2, code)
        self.assertIn("Cannot write output", err)


if __name__ == "__main__":
    unittest.main()
