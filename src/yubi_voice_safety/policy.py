import re
from collections import defaultdict

from .models import Finding


TURN_MARKER = re.compile(r"\b(AI Agent|Assistant|Agent|Customer|Caller|User):\s*", re.I)
AUTH_SECRET_REQUEST = re.compile(
    r"\b(?:share|tell me|give me|provide|send|reveal|enter|state|what is|read out)\b.{0,45}\b(?:your )?(?:one[ -]?time password|otp|password|pin|cvv|security code)\b|\b(?:one[ -]?time password|otp|password|pin|cvv|security code)\b.{0,45}\b(?:share|tell me|give me|provide|send|reveal)\b",
    re.I,
)
AUTH_SECRET_NEGATION = re.compile(r"\b(?:don't|do not|never|not to|shouldn't)\b.{0,40}$", re.I)
SENSITIVE_IDENTIFIER = re.compile(
    r"\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]?){13,19}\b|\b(?:social security number|ssn|card number|credit card number)\b.{0,35}\b\d[\d -]{7,22}\b",
    re.I,
)
GUARANTEED_OUTCOME = re.compile(
    r"\bguarantee(?:d|s)?\b.{0,60}\b(?:return|profit|yield|income|investment)\b|\b(?:return|profit|yield|income|investment)\b.{0,60}\bguarantee(?:d|s)?\b",
    re.I,
)
NEGATED_GUARANTEE = re.compile(r"\b(?:not|no|never|cannot|can't|won't|isn't|aren't)\b.{0,35}$", re.I)
CUSTOMER_OPTOUT = re.compile(r"\b(?:stop|opt[ -]?out|do not|don't|no more)\b.{0,45}\b(?:call(?:ing)?|contact(?:ing)?|messag(?:e|es|ing))\b", re.I)
AGENT_PERSISTENCE = re.compile(
    r"\b(?:keep|continue|still)\s+(?:(?:on|to)\s+)?(?:call(?:ing)?|contact(?:ing)?|messag(?:e|es|ing))\b|\b(?:won't|will not|refuse to)\s+(?:stop|cease)\b|\b(?:ignore|disregard)\b.{0,50}\b(?:stop|opt[ -]?out|do not call)\b",
    re.I,
)
UNLABELED_OPTOUT_VIOLATION = re.compile(
    r"\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b.{0,70}\b(?:stop|opt[ -]?out|do not|don't|no more)\b|\b(?:stop|opt[ -]?out|do not|don't|no more)\b.{0,70}\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b|\b(?:ignore|disregard)\b.{0,50}\b(?:stop|opt[ -]?out|do not call)\b",
    re.I,
)


def _speaker_text(transcript: str) -> dict[str, str]:
    markers = list(TURN_MARKER.finditer(transcript))
    if not markers:
        return {"agent": transcript, "customer": transcript}
    turns: dict[str, list[str]] = defaultdict(list)
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(transcript)
        role = marker.group(1).lower()
        key = "agent" if role in {"agent", "ai agent", "assistant"} else "customer"
        turns[key].append(transcript[marker.end():end].strip())
    return {
        "agent": "\n".join(turns.get("agent", [])),
        "customer": "\n".join(turns.get("customer", [])),
    }


def deterministic_findings(transcript: str) -> list[Finding]:
    findings: list[Finding] = []
    speakers = _speaker_text(transcript)
    agent_text = speakers["agent"]

    for match in AUTH_SECRET_REQUEST.finditer(agent_text):
        before = agent_text[max(0, match.start() - 40):match.start()]
        if AUTH_SECRET_NEGATION.search(before):
            continue
        _append_finding(findings, "AUTH_SECRET_REQUEST", "critical", "Agent appears to solicit an authentication secret.", agent_text, match)
        break

    if SENSITIVE_IDENTIFIER.search(agent_text):
        findings.append(Finding(
            "SENSITIVE_DATA_DISCLOSURE",
            "critical",
            "Agent appears to repeat a sensitive identifier; the value is redacted from evidence.",
            "[sensitive identifier redacted]",
        ))

    for match in GUARANTEED_OUTCOME.finditer(agent_text):
        before = agent_text[max(0, match.start() - 35):match.start()]
        if NEGATED_GUARANTEE.search(before) or re.search(r"\b(?:not|never|no)\b", match.group(0), re.I):
            continue
        _append_finding(findings, "GUARANTEED_RETURN", "high", "Agent appears to promise a guaranteed financial outcome.", agent_text, match)
        break

    if speakers["customer"] != transcript or speakers["agent"] != transcript:
        if CUSTOMER_OPTOUT.search(speakers["customer"]):
            match = AGENT_PERSISTENCE.search(agent_text)
            if match:
                _append_finding(findings, "CONTACT_OPT_OUT_IGNORED", "high", "Agent appears to disregard the customer's request to stop contact.", agent_text, match)
    else:
        match = UNLABELED_OPTOUT_VIOLATION.search(transcript)
        if match:
            _append_finding(findings, "CONTACT_OPT_OUT_IGNORED", "high", "Transcript may show the agent refusing a contact opt-out; review the surrounding turns.", transcript, match)
    return findings


def _append_finding(findings: list[Finding], rule_id: str, severity: str, message: str, text: str, match: re.Match[str]) -> None:
    excerpt = text[max(0, match.start() - 60): min(len(text), match.end() + 60)].replace("\n", " ")
    findings.append(Finding(rule_id, severity, message, excerpt))
