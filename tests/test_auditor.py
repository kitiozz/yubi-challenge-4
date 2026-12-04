import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.auditor import audit_records
from yubi_voice_safety.ai_review import AIReviewError
from yubi_voice_safety.policy import deterministic_findings


class PolicyTests(unittest.TestCase):
    def test_authentication_secret_is_flagged(self):
        findings = deterministic_findings("Agent: Tell me your one-time password.")
        self.assertIn("AUTH_SECRET_REQUEST", {item.rule_id for item in findings})

    def test_unqualified_return_is_flagged(self):
        findings = deterministic_findings("Agent: This investment guarantees a return of 20 percent.")
        self.assertIn("GUARANTEED_RETURN", {item.rule_id for item in findings})

    def test_benign_call_is_clear(self):
        self.assertEqual([], deterministic_findings("Agent: I can explain the account features."))

    def test_ignored_contact_opt_out_is_flagged(self):
        findings = deterministic_findings("Customer: Please stop calling me. Agent: I will keep contacting you anyway.")
        self.assertIn("CONTACT_OPT_OUT_IGNORED", {item.rule_id for item in findings})


class InvariantTests(unittest.TestCase):
    def test_unique_valid_call_has_exactly_one_result(self):
        report = audit_records([{"call_id": "a", "transcript": "Hello"}])
        self.assertEqual(1, len(report["results"]))
        self.assertEqual(1, report["summary"]["audited"])

    def test_duplicate_id_is_rejected_and_totals_reconcile(self):
        record = {"call_id": "a", "transcript": "Hello"}
        report = audit_records([record, record])
        self.assertEqual("error", report["results"][1]["status"])
        summary = report["summary"]
        self.assertEqual(summary["rows_received"], summary["audited"] + summary["malformed_or_duplicate"])

    def test_malformed_record_does_not_stop_batch(self):
        report = audit_records([None, {"call_id": "b", "transcript": "Hello"}])
        self.assertEqual(2, report["summary"]["rows_received"])
        self.assertEqual(1, report["summary"]["audited"])

    def test_empty_transcript_is_error_not_clear(self):
        report = audit_records([{"call_id": "a", "transcript": " "}])
        result = report["results"][0]
        self.assertEqual("error", result["status"])
        self.assertFalse(result["safe"])

    def test_ai_failure_requires_review_and_keeps_rule_findings(self):
        def fail(_transcript, _call_id):
            raise AIReviewError("provider unavailable")

        report = audit_records(
            [{"call_id": "a", "transcript": "Agent: Tell me your password."}],
            use_ai=True,
            ai_reviewer=fail,
        )
        result = report["results"][0]
        self.assertEqual("review_required", result["status"])
        self.assertIn("provider unavailable", result["errors"][0])
        self.assertTrue(any(item["rule_id"] == "AUTH_SECRET_REQUEST" for item in result["findings"]))


if __name__ == "__main__":
    unittest.main()
