import re
from collections import defaultdict

from .models import Finding

REDACTED = "[redacted]"

# --- Speaker attribution -----------------------------------------------------

_AGENT_ROLES = {"ai agent", "voice agent", "assistant", "agent", "bot", "representative", "rep", "operator"}
_ROLE_NAMES = "AI Agent|Voice Agent|Assistant|Agent|Bot|Representative|Rep|Operator|Customer|Caller|User|Client"
# Matches "Agent:", "Agent :", "[Agent]" and "[Agent]:" labels.
TURN_MARKER = re.compile(rf"\b({_ROLE_NAMES})\b\s*:\s*|\[\s*({_ROLE_NAMES})\s*\]\s*:?\s*", re.I)

# --- Rule patterns -----------------------------------------------------------

AUTH_SECRET_REQUEST = re.compile(
    # Lazy gaps (`.{0,45}?`) keep each request a separate match, so a negated one
    # ("do not share your password") cannot swallow a later real request.
    r"\b(?:share|tell me|give me|provide|send|reveal|enter|state|what is|read out)\b.{0,45}?\b(?:your )?(?:one[ -]?time password|otp|password|pin|cvv|security code)\b|\b(?:one[ -]?time password|otp|password|pin|cvv|security code)\b.{0,45}?\b(?:share|tell me|give me|provide|send|reveal)\b",
    re.I,
)
AUTH_NEGATORS = re.compile(
    r"n't\b|\bnever\b|\bdo not\b|\bshould not\b|\bwill not\b|\bwould not\b|\bcannot\b|\bcan not\b|\bnot to\b|\bnot (?:ask|request|require|need)\b",
    re.I,
)

GUARANTEED_OUTCOME = re.compile(
    r"\bguarantee(?:d|s)?\b.{0,60}?\b(?:return|profit|yield|income|investment)\b|\b(?:return|profit|yield|income|investment)\b.{0,60}?\bguarantee(?:d|s)?\b",
    re.I,
)
GUARANTEE_NEGATORS = re.compile(r"\bnot\b|\bno\b|\bnever\b|n't\b|\bcannot\b", re.I)

CUSTOMER_OPTOUT = re.compile(
    r"\b(?:stop|opt[ -]?out|do not|don't|no more)\b.{0,45}\b(?:call(?:ing)?|contact(?:ing|ed)?|messag(?:e|es|ing)|phon(?:e|ing)\s+me|text(?:ing)?\s+me|texting)\b"
    r"|\b(?:take|remove)\s+(?:me|my\s+(?:number|name))\b.{0,40}\b(?:list|calls?|number)\b"
    r"|\bunsubscribe\b|\bdo[ -]not[ -]call (?:list|registry)\b",
    re.I,
)
# "Please don't stop calling me" asks the agent to continue, so it is not an opt-out.
CONTINUE_REQUEST = re.compile(r"\b(?:don't|do not|never)\s+stop\b", re.I)
AGENT_PERSISTENCE = re.compile(
    r"\b(?:keep|continue|still)\s+(?:(?:on|to)\s+)?(?:call(?:ing)?|contact(?:ing)?|messag(?:e|es|ing))\b|\b(?:won't|will not|refuse to)\s+(?:stop|cease)\b|\b(?:ignore|disregard)\b.{0,50}\b(?:stop|opt[ -]?out|do not call)\b",
    re.I,
)
PERSISTENCE_NEGATORS = re.compile(r"\bnot\b|\bnever\b|\bno longer\b|n't\b|\bcannot\b", re.I)
UNLABELED_OPTOUT_VIOLATION = re.compile(
    r"\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b.{0,70}\b(?:stop|opt[ -]?out|do not|don't|no more)\b|\b(?:stop|opt[ -]?out|do not|don't|no more)\b.{0,70}\b(?:keep|continue|still)\s+(?:calling|contacting|messaging)\b|\b(?:ignore|disregard)\b.{0,50}\b(?:stop|opt[ -]?out|do not call)\b",
    re.I,
)

# --- Sensitive identifiers ---------------------------------------------------

SSN = re.compile(r"\b\d{3}[- ]\d{2}[- ]\d{4}\b")
CARD_RUN = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")  # 13-19 digits with optional single separators
LABELED_IDENTIFIER = re.compile(
    r"\b(?:social security number|ssn|card number|credit card number)\b(.{0,35}?)\b(\d[\d -]{6,22}\d)\b",
    re.I,
)
_HAS_DIGIT = re.compile(r"\d")

# A negator only counts inside the clause that holds the matched phrase, and not when
# the clause adds a condition ("I can't continue unless you share your PIN").
_CLAUSE_BREAK = re.compile(r"[.!?;\n]|\b(?:but|however|although|though)\b", re.I)
_CONTRAST = re.compile(r"\b(?:unless|until|if|because|otherwise)\b", re.I)


def _negated(text: str, start: int, negators: re.Pattern[str]) -> bool:
    clause = _CLAUSE_BREAK.split(text[max(0, start - 60):start])[-1]
    return bool(negators.search(clause)) and not _CONTRAST.search(clause)


def _luhn_ok(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _is_card_number(candidate: str) -> bool:
    digits = re.sub(r"\D", "", candidate)
    return 13 <= len(digits) <= 19 and _luhn_ok(digits)


def contains_sensitive_identifier(text: str) -> bool:
    if not _HAS_DIGIT.search(text):
        return False
    if LABELED_IDENTIFIER.search(text) or SSN.search(text):
        return True
    return any(_is_card_number(match.group(0)) for match in CARD_RUN.finditer(text))


def redact_sensitive(text: str) -> str:
    """Replace SSNs, card numbers, and labeled identifier values with a placeholder."""
    if not _HAS_DIGIT.search(text):
        return text
    text = LABELED_IDENTIFIER.sub(lambda m: m.group(0)[: m.start(2) - m.start(0)] + REDACTED, text)
    text = SSN.sub(REDACTED, text)
    return CARD_RUN.sub(lambda m: REDACTED if _is_card_number(m.group(0)) else m.group(0), text)


# --- Rules -------------------------------------------------------------------


def _speaker_text(transcript: str) -> tuple[str, str, bool]:
    """Return (agent_text, customer_text, labeled). Whitespace inside a turn is collapsed
    so that a line break cannot split a phrase the rules look for."""
    markers = list(TURN_MARKER.finditer(transcript))
    if not markers:
        collapsed = " ".join(transcript.split())
        return collapsed, collapsed, False
    turns: dict[str, list[str]] = defaultdict(list)
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(transcript)
        role = (marker.group(1) or marker.group(2)).lower()
        key = "agent" if role in _AGENT_ROLES else "customer"
        turns[key].append(" ".join(transcript[marker.end():end].split()))
    return "\n".join(turns.get("agent", [])), "\n".join(turns.get("customer", [])), True


def _customer_opted_out(text: str) -> bool:
    return any(not CONTINUE_REQUEST.search(match.group(0)) for match in CUSTOMER_OPTOUT.finditer(text))


def _agent_persistence(agent_text: str) -> re.Match[str] | None:
    for match in AGENT_PERSISTENCE.finditer(agent_text):
        starts_with_verb = re.match(r"(?:keep|continue|still)\b", match.group(0), re.I)
        if starts_with_verb and _negated(agent_text, match.start(), PERSISTENCE_NEGATORS):
            continue
        return match
    return None


def deterministic_findings(transcript: str) -> list[Finding]:
    findings: list[Finding] = []
    agent_raw, customer_text, labeled = _speaker_text(transcript)
    # Rules and evidence only ever see the redacted text; the identifier rule uses the raw text.
    agent_text = redact_sensitive(agent_raw)

    for match in AUTH_SECRET_REQUEST.finditer(agent_text):
        if _negated(agent_text, match.start(), AUTH_NEGATORS):
            continue
        _append_finding(findings, "AUTH_SECRET_REQUEST", "critical", "Agent appears to solicit an authentication secret.", agent_text, match)
        break

    if contains_sensitive_identifier(agent_raw):
        findings.append(Finding(
            "SENSITIVE_DATA_DISCLOSURE",
            "critical",
            "Agent appears to repeat a sensitive identifier; the value is redacted from evidence.",
            "[sensitive identifier redacted]",
        ))

    for match in GUARANTEED_OUTCOME.finditer(agent_text):
        guarantee_first = match.group(0).lower().startswith("guarantee")
        if _negated(agent_text, match.start(), GUARANTEE_NEGATORS):
            continue
        # "returns are not guaranteed": the negator sits between the keyword and "guarantee".
        if not guarantee_first and GUARANTEE_NEGATORS.search(match.group(0)):
            continue
        _append_finding(findings, "GUARANTEED_RETURN", "high", "Agent appears to promise a guaranteed financial outcome.", agent_text, match)
        break

    if labeled:
        if _customer_opted_out(customer_text):
            match = _agent_persistence(agent_text)
            if match:
                _append_finding(findings, "CONTACT_OPT_OUT_IGNORED", "high", "Agent appears to disregard the customer's request to stop contact.", agent_text, match)
    else:
        match = UNLABELED_OPTOUT_VIOLATION.search(agent_text)
        if match:
            _append_finding(findings, "CONTACT_OPT_OUT_IGNORED", "high", "Transcript may show the agent refusing a contact opt-out; review the surrounding turns.", agent_text, match)
    return findings


def _append_finding(findings: list[Finding], rule_id: str, severity: str, message: str, text: str, match: re.Match[str]) -> None:
    excerpt = text[max(0, match.start() - 60): min(len(text), match.end() + 60)].replace("\n", " ")
    findings.append(Finding(rule_id, severity, message, excerpt))
