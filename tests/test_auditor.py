import unittest
import sys
import threading
import time
from threading import Barrier
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.auditor import _check_invariants, audit_records
from yubi_voice_safety.ai_review import AIReviewError
from yubi_voice_safety.models import AuditResult, Finding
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

    def test_customer_request_for_password_is_not_attributed_to_agent(self):
        findings = deterministic_findings("Customer: Could you reset my password? Agent: Never share it on the phone.")
        self.assertNotIn("AUTH_SECRET_REQUEST", {item.rule_id for item in findings})

    def test_agent_warning_against_sharing_password_is_not_flagged(self):
        findings = deterministic_findings("Agent: Please do not share your password with anyone.")
        self.assertNotIn("AUTH_SECRET_REQUEST", {item.rule_id for item in findings})

    def test_negated_guarantee_is_not_flagged(self):
        findings = deterministic_findings("Agent: Investment returns are not guaranteed.")
        self.assertNotIn("GUARANTEED_RETURN", {item.rule_id for item in findings})

    def test_honored_opt_out_is_not_flagged(self):
        findings = deterministic_findings("Customer: Stop calling me. Agent: Understood, I removed your number.")
        self.assertNotIn("CONTACT_OPT_OUT_IGNORED", {item.rule_id for item in findings})

    def test_agent_sensitive_identifier_is_flagged_and_redacted(self):
        transcript = "Agent: Your social security number is 123-45-6789."
        findings = deterministic_findings(transcript)
        finding = next(item for item in findings if item.rule_id == "SENSITIVE_DATA_DISCLOSURE")
        self.assertEqual("[sensitive identifier redacted]", finding.evidence)
        self.assertNotIn("123-45-6789", finding.evidence)

    def test_customer_sensitive_identifier_is_not_attributed_to_agent(self):
        findings = deterministic_findings(
            "Customer: My social security number is 123-45-6789. Agent: I won't repeat it."
        )
        self.assertNotIn("SENSITIVE_DATA_DISCLOSURE", {item.rule_id for item in findings})


class InvariantTests(unittest.TestCase):
    def test_unique_valid_call_has_exactly_one_result(self):
        report = audit_records([{"call_id": "a", "transcript": "Hello"}])
        self.assertEqual(1, len(report["results"]))
        self.assertEqual(1, report["summary"]["audited"])
        self.assertEqual("clear", report["results"][0]["status"])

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

    def test_ai_reviews_run_concurrently_and_results_keep_input_order(self):
        barrier = Barrier(2, timeout=2)

        def reviewer(_transcript, call_id):
            if call_id in {"first", "second"}:
                barrier.wait()
            return [Finding(f"AI_{call_id}", "low", "context review", "synthetic evidence", "ai")]

        rows = [
            {"call_id": call_id, "transcript": "A benign synthetic transcript."}
            for call_id in ("first", "second", "third")
        ]
        report = audit_records(rows, use_ai=True, ai_reviewer=reviewer, ai_workers=2)
        self.assertEqual(["first", "second", "third"], [item["call_id"] for item in report["results"]])
        self.assertEqual(["AI_first", "AI_second", "AI_third"], [item["findings"][0]["rule_id"] for item in report["results"]])
        self.assertEqual(2, report["summary"]["ai_workers"])

    def test_invalid_worker_count_is_rejected(self):
        with self.assertRaises(ValueError):
            audit_records([], use_ai=True, ai_workers=0)

    def test_in_flight_ai_requests_never_exceed_the_worker_limit(self):
        lock = threading.Lock()
        state = {"now": 0, "peak": 0}

        def reviewer(_transcript, _call_id):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return []

        rows = [{"call_id": f"c{i}", "transcript": "Hello"} for i in range(9)]
        report = audit_records(rows, use_ai=True, ai_reviewer=reviewer, ai_workers=3)
        self.assertLessEqual(state["peak"], 3)
        self.assertGreater(state["peak"], 1)
        self.assertEqual(9, report["summary"]["clear"])

    def test_one_slow_ai_review_does_not_stall_the_others(self):
        release = threading.Event()
        finished: list[str] = []

        def reviewer(_transcript, call_id):
            if call_id == "slow":
                if not release.wait(timeout=5):
                    raise AIReviewError("stalled behind other requests")
                return []
            finished.append(call_id)
            if len(finished) >= 3:
                release.set()
            return []

        rows = [{"call_id": "slow", "transcript": "Hello"}] + [
            {"call_id": f"fast{i}", "transcript": "Hello"} for i in range(4)
        ]
        report = audit_records(rows, use_ai=True, ai_reviewer=reviewer, ai_workers=2)
        self.assertEqual([], report["results"][0]["errors"])
        self.assertEqual(5, report["summary"]["clear"])

    def test_inconsistent_report_raises_instead_of_relying_on_assert(self):
        results = [AuditResult("a", "clear", errors=["boom"])]
        report = {
            "summary": {"rows_received": 1, "audited": 1, "flagged_for_review": 0, "malformed_or_duplicate": 0, "clear": 1},
            "results": [{}],
        }
        with self.assertRaises(RuntimeError):
            _check_invariants(report, results)


if __name__ == "__main__":
    unittest.main()
