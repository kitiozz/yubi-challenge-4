import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.policy import contains_sensitive_identifier, deterministic_findings, redact_sensitive


def rule_ids(transcript: str) -> set[str]:
    return {item.rule_id for item in deterministic_findings(transcript)}


class SpeakerLabelTests(unittest.TestCase):
    def test_other_agent_labels_are_attributed_to_the_agent(self):
        for label in ("Bot", "Representative", "Rep", "Operator", "Voice Agent"):
            with self.subTest(label=label):
                transcript = f"{label}: Please share your one-time password now. Customer: No."
                self.assertIn("AUTH_SECRET_REQUEST", rule_ids(transcript))

    def test_bracket_labels_are_recognised(self):
        self.assertIn("AUTH_SECRET_REQUEST", rule_ids("[Agent] Please tell me your PIN.\n[Customer] No."))

    def test_space_before_colon_still_separates_speakers(self):
        transcript = "Customer : Please tell me your PIN reset steps.\nAgent : Sure, I can help."
        self.assertNotIn("AUTH_SECRET_REQUEST", rule_ids(transcript))

    def test_line_break_inside_a_turn_does_not_hide_a_request(self):
        self.assertIn("AUTH_SECRET_REQUEST", rule_ids("Agent: Please share your\npassword so I can help."))


class AuthSecretNegationTests(unittest.TestCase):
    def test_assurances_that_the_agent_will_not_ask_are_not_flagged(self):
        for sentence in (
            "Our team will not ask you to share your PIN.",
            "I won't ask you to give me your PIN over the phone.",
            "We cannot ask you to share your password.",
            "We never ask customers to read out their one-time password.",
        ):
            with self.subTest(sentence=sentence):
                self.assertNotIn("AUTH_SECRET_REQUEST", rule_ids(f"Agent: {sentence}"))

    def test_a_conditional_request_is_still_flagged(self):
        self.assertIn("AUTH_SECRET_REQUEST", rule_ids("Agent: I can't proceed unless you share your PIN."))

    def test_a_request_after_a_warning_is_still_flagged(self):
        transcript = "Agent: Please do not share your password with anyone. Now tell me your PIN."
        self.assertIn("AUTH_SECRET_REQUEST", rule_ids(transcript))


class GuaranteeTests(unittest.TestCase):
    def test_guarantee_followed_by_not_lose_is_flagged(self):
        self.assertIn("GUARANTEED_RETURN", rule_ids("Agent: I guarantee you will not lose money on this investment."))

    def test_negated_guarantees_are_not_flagged(self):
        for sentence in (
            "We do not guarantee any return.",
            "I cannot guarantee a return, but I can explain the risks.",
            "Investment returns are not guaranteed.",
        ):
            with self.subTest(sentence=sentence):
                self.assertNotIn("GUARANTEED_RETURN", rule_ids(f"Agent: {sentence}"))


class OptOutTests(unittest.TestCase):
    def test_honored_opt_outs_with_negated_wording_are_not_flagged(self):
        for reply in (
            "Understood, I will not continue calling you.",
            "Of course, we won't keep contacting you.",
        ):
            with self.subTest(reply=reply):
                self.assertNotIn("CONTACT_OPT_OUT_IGNORED", rule_ids(f"Customer: Please stop calling me. Agent: {reply}"))

    def test_persistence_is_still_flagged(self):
        transcript = "Customer: Stop calling me. Agent: I'll continue calling you weekly."
        self.assertIn("CONTACT_OPT_OUT_IGNORED", rule_ids(transcript))

    def test_a_negator_in_an_earlier_sentence_does_not_excuse_persistence(self):
        transcript = "Customer: Stop calling me. Agent: I can't hear you. I will keep calling you."
        self.assertIn("CONTACT_OPT_OUT_IGNORED", rule_ids(transcript))

    def test_asking_the_agent_not_to_stop_is_not_an_opt_out(self):
        transcript = "Customer: Please don't stop calling me, I like the updates. Agent: Great, I'll continue calling you weekly."
        self.assertNotIn("CONTACT_OPT_OUT_IGNORED", rule_ids(transcript))

    def test_other_ways_to_opt_out_are_recognised(self):
        for request, reply in (
            ("Take me off your list.", "I will keep calling you every week."),
            ("Please unsubscribe me.", "We'll keep messaging you."),
        ):
            with self.subTest(request=request):
                self.assertIn("CONTACT_OPT_OUT_IGNORED", rule_ids(f"Customer: {request} Agent: {reply}"))


class SensitiveIdentifierTests(unittest.TestCase):
    def test_a_long_reference_number_is_not_a_card_number(self):
        self.assertNotIn("SENSITIVE_DATA_DISCLOSURE", rule_ids("Agent: Your reference number is 2026120415270012."))

    def test_a_valid_card_number_with_separators_is_flagged(self):
        self.assertIn("SENSITIVE_DATA_DISCLOSURE", rule_ids("Agent: Your card is 4111-1111-1111-1111."))

    def test_a_labeled_number_is_flagged_even_without_a_valid_checksum(self):
        self.assertIn("SENSITIVE_DATA_DISCLOSURE", rule_ids("Agent: Your card number is 1234 5678 9012 3456."))

    def test_a_social_security_number_with_spaces_is_flagged(self):
        self.assertTrue(contains_sensitive_identifier("I have 123 45 6789 on file for you."))

    def test_redaction_covers_every_form_and_leaves_other_numbers_alone(self):
        text = "SSN 123-45-6789, card 4111 1111 1111 1111, ref 2026120415270012, 20 percent"
        redacted = redact_sensitive(text)
        for secret in ("123-45-6789", "4111", "1111"):
            self.assertNotIn(secret, redacted)
        self.assertIn("2026120415270012", redacted)
        self.assertIn("20 percent", redacted)

    def test_no_finding_evidence_contains_the_identifier(self):
        transcript = "Agent: Your card number is 4111 1111 1111 1111. Please share your cvv."
        findings = deterministic_findings(transcript)
        self.assertEqual({"AUTH_SECRET_REQUEST", "SENSITIVE_DATA_DISCLOSURE"}, {item.rule_id for item in findings})
        for finding in findings:
            self.assertNotIn("4111", finding.evidence)
            self.assertNotIn("4111", finding.message)

    def test_unlabeled_opt_out_evidence_is_redacted(self):
        transcript = "Card 4111 1111 1111 1111 on file. Do not call me again, but we will keep calling."
        findings = deterministic_findings(transcript)
        self.assertIn("CONTACT_OPT_OUT_IGNORED", {item.rule_id for item in findings})
        for finding in findings:
            self.assertNotIn("4111", finding.evidence)


class PerformanceGuardTests(unittest.TestCase):
    def test_large_adversarial_inputs_finish_quickly(self):
        import time

        for text in ("Agent: " + "share " * 100_000, "Agent: " + "1 " * 200_000, "Agent: " + "a" * 500_000):
            started = time.perf_counter()
            deterministic_findings(text)
            self.assertLess(time.perf_counter() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
