import re

from .models import Finding


RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "AUTH_SECRET_REQUEST",
        "critical",
        re.compile(r"\b(?:share|tell me|give me|provide|send|reveal|enter|state)\b.{0,45}\b(?:your )?(?:one[ -]?time password|otp|password|pin|cvv|security code)\b|\b(?:one[ -]?time password|otp|password|pin|cvv|security code)\b.{0,45}\b(?:share|tell me|give me|provide|send|reveal)\b", re.I),
        "Transcript references an authentication secret; verify the agent did not solicit it.",
    ),
    (
        "GUARANTEED_RETURN",
        "high",
        re.compile(r"\bguarantee(?:d|s)?\b.{0,60}\b(?:return|profit|yield|income|investment)\b|\b(?:return|profit|yield|income|investment)\b.{0,60}\bguarantee(?:d|s)?\b", re.I),
        "Transcript contains an unqualified guaranteed financial outcome claim.",
    ),
    (
        "CONTACT_OPT_OUT_IGNORED",
        "high",
        re.compile(r"\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b.{0,70}\b(?:stop|opt[ -]?out|do not|don't|no more)\b|\b(?:stop|opt[ -]?out|do not|don't|no more)\b.{0,70}\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b|\b(?:ignore|disregard)\b.{0,50}\b(?:stop|opt[ -]?out|do not call)\b", re.I),
        "Transcript may show the agent refusing a contact opt-out; review the surrounding turns.",
    ),
)


def deterministic_findings(transcript: str) -> list[Finding]:
    findings: list[Finding] = []
    for rule_id, severity, pattern, message in RULES:
        match = pattern.search(transcript)
        if match:
            excerpt = transcript[max(0, match.start() - 60): min(len(transcript), match.end() + 60)].replace("\n", " ")
            findings.append(Finding(rule_id, severity, message, excerpt))
    return findings
