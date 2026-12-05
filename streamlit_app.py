"""Small browser demo for the VoiceGuard transcript auditor."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from yubi_voice_safety.ai_review import AIReviewError, explain_findings  # noqa: E402
from yubi_voice_safety.auditor import audit_records  # noqa: E402

MAX_UPLOAD_BYTES = 1_000_000
MAX_CALLS = 200


def load_samples() -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    sample_path = ROOT / "data" / "sample_calls.jsonl"
    for line in sample_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            samples.append(json.loads(line))
    return samples


def parse_jsonl(content: str) -> tuple[list[Any], list[str]]:
    records: list[Any] = []
    errors: list[str] = []
    # Split on "\n" only (like the CLI): str.splitlines() also breaks on characters such as
    # U+2028, which are legal inside a JSON string.
    for line_number, line in enumerate(content.removeprefix("﻿").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            records.append(None)
            errors.append(f"Line {line_number}: invalid JSON ({exc.msg}).")
    return records, errors


def _setting(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    try:
        secret = st.secrets.get(name, "")
    except Exception:
        secret = ""
    return str(secret).strip() or None


def _ai_credentials() -> tuple[str | None, str | None]:
    # Prefer Gemini when both are configured, so adding a free-tier key takes effect.
    gemini_key = _setting("GEMINI_API_KEY")
    if gemini_key:
        return "gemini", gemini_key
    openai_key = _setting("OPENAI_API_KEY")
    if openai_key:
        return "openai", openai_key
    return None, None


def _rule_based_explanation(findings: list[dict[str, str]]) -> str:
    """Explain the recorded rule findings locally when the AI provider is unavailable."""
    parts = []
    for finding in findings[:3]:
        rule_id = str(finding.get("rule_id", "safety rule"))[:80]
        severity = str(finding.get("severity", "review"))[:20]
        message = str(finding.get("message", "A safety concern was identified."))[:500]
        evidence = str(finding.get("evidence", ""))[:300]
        detail = f" Evidence: {evidence}" if evidence else ""
        parts.append(f"{severity.title()} finding {rule_id}: {message}{detail}")
    return " ".join(parts) + " Review the full call context and applicable policy before deciding what action to take."


def show_report(report: dict[str, Any], *, report_slot: str) -> None:
    summary = report["summary"]
    left, middle, right = st.columns(3)
    left.metric("Calls checked", summary["audited"])
    middle.metric("Need a closer look", summary["flagged_for_review"])
    right.metric("Malformed or duplicate", summary["malformed_or_duplicate"])

    if summary["audited"] == 0:
        st.error("No calls could be audited, so nothing was checked. Fix the input problems below and try again.")
    elif summary["flagged_for_review"] or summary["malformed_or_duplicate"]:
        st.warning("Some calls have findings, or some rows could not be audited. Review the details below.")
    else:
        st.success("No rule-based concerns were found in these calls.")

    status_icons = {"review_required": "⚠️", "error": "❌", "clear": "✓"}
    explanation_key = f"voiceguard_explanations_{report_slot}"
    explanations = st.session_state.setdefault(explanation_key, {})
    fallback_key = f"voiceguard_fallback_explanations_{report_slot}"
    fallback_explanations = st.session_state.setdefault(fallback_key, {})
    for result in report["results"]:
        icon = status_icons.get(result["status"], "❔")
        with st.expander(f"{icon} {result['call_id']} · {result['status']}"):
            if result["findings"]:
                for finding in result["findings"]:
                    st.markdown(f"**{finding['severity'].title()} · {finding['rule_id']}**")
                    st.write(finding["message"])
                    if finding["evidence"]:
                        st.caption(f"Evidence: {finding['evidence']}")
                explanation = explanations.get(result["call_id"])
                if explanation:
                    st.info(f"AI explanation: {explanation}")
                elif result["call_id"] in fallback_explanations:
                    st.info(f"Rule-based explanation (offline fallback): {fallback_explanations[result['call_id']]}")
                elif st.button(
                    "Explain these findings with AI",
                    key=f"explain-{report_slot}-{result['call_id']}",
                ):
                    provider, api_key = _ai_credentials()
                    if not provider or not api_key:
                        fallback_explanations[result["call_id"]] = _rule_based_explanation(result["findings"])
                        st.info(f"Rule-based explanation (offline fallback): {fallback_explanations[result['call_id']]}")
                    else:
                        with st.spinner("Generating an explanation from the redacted findings…"):
                            try:
                                explanations[result["call_id"]] = explain_findings(
                                    result["findings"], api_key=api_key, provider=provider
                                )
                                st.info(f"AI explanation: {explanations[result['call_id']]}")
                            except AIReviewError as exc:
                                st.warning(f"AI explanation is unavailable: {exc}")
                                fallback_explanations[result["call_id"]] = _rule_based_explanation(result["findings"])
                                st.info(
                                    "Rule-based explanation (offline fallback): "
                                    f"{fallback_explanations[result['call_id']]}"
                                )
            if result["errors"]:
                for error in result["errors"]:
                    st.error(error)
            if not result["findings"] and not result["errors"]:
                st.caption("No findings for this call.")

    if report.get("input_errors"):
        with st.expander("Input parsing notes"):
            for error in report["input_errors"]:
                st.write(f"- {error}")

    downloadable_report = dict(report)
    downloadable_report["results"] = [dict(result) for result in report["results"]]
    for result in downloadable_report["results"]:
        explanation = explanations.get(result["call_id"])
        if explanation:
            result["ai_explanation"] = explanation
        fallback = fallback_explanations.get(result["call_id"])
        if fallback and not explanation:
            result["rule_based_explanation"] = fallback

    st.download_button(
        "Download audit report",
        data=json.dumps(downloadable_report, indent=2, ensure_ascii=False),
        file_name="voiceguard-audit.json",
        mime="application/json",
        use_container_width=True,
        key=f"download-{report_slot}",
    )


st.set_page_config(page_title="Yubi VoiceGuard", page_icon="🛡️", layout="wide")
st.title("Yubi VoiceGuard")
st.write("A quick, explainable safety check for voice-agent call transcripts.")

with st.sidebar:
    st.subheader("About this demo")
    st.write(
        "Safety findings come from deterministic rules. You can optionally ask an AI model "
        "to explain a flagged call; it cannot change findings or severity."
    )
    ai_provider, _ = _ai_credentials()
    if ai_provider == "gemini":
        st.caption(
            "AI explanations use Gemini when you click the button. Only redacted findings—not "
            "the transcript—are sent. Google may use free-tier content to improve its products; "
            "use synthetic examples only."
        )
    elif ai_provider == "openai":
        st.caption(
            "AI explanations use OpenAI when you click the button. Only redacted findings—not "
            "the transcript—are sent."
        )
    else:
        st.caption(
            "AI explanations are optional. Add GEMINI_API_KEY or OPENAI_API_KEY to environment "
            "or Streamlit app secrets to enable them."
        )
    st.info("Use the synthetic examples here. Don’t upload real customer calls or personal information.")

samples = load_samples()
sample_by_id = {sample["call_id"]: sample for sample in samples}
tab_single, tab_batch = st.tabs(["Check one call", "Check a JSONL batch"])

with tab_single:
    sample_options = ["Write my own"] + list(sample_by_id)
    selected_sample = st.selectbox(
        "Start with an example (or write your own)",
        sample_options,
        format_func=lambda value: f"Example: {value}" if value != "Write my own" else value,
    )
    selected = sample_by_id.get(selected_sample, {})
    call_id = st.text_input(
        "Call ID",
        value=selected.get("call_id", "demo-call-001"),
        key=f"single-id-{selected_sample}",
    )
    transcript = st.text_area(
        "Transcript",
        value=selected.get("transcript", ""),
        height=180,
        placeholder="Agent: ...\nCustomer: ...",
        key=f"single-transcript-{selected_sample}",
    )
    if st.button("Review this call", type="primary", use_container_width=True):
        if len(transcript) > 50_000:
            st.error("For this demo, a transcript must be no longer than 50,000 characters.")
        else:
            st.session_state["voiceguard_single_report"] = audit_records(
                [{"call_id": call_id, "transcript": transcript}]
            )
            st.session_state["voiceguard_explanations_single"] = {}

    report = st.session_state.get("voiceguard_single_report")
    if report is not None:
        st.divider()
        show_report(report, report_slot="single")

with tab_batch:
    source = st.radio("Choose input", ["Sample file", "Upload JSONL", "Paste JSONL"], horizontal=True)
    content: str | None = None
    if source == "Sample file":
        content = (ROOT / "data" / "sample_calls.jsonl").read_text(encoding="utf-8")
        st.caption(f"Loaded {len(samples)} synthetic calls from the project sample file.")
    elif source == "Upload JSONL":
        upload = st.file_uploader("Choose a .jsonl file", type=["jsonl"])
        if upload is not None:
            if upload.size > MAX_UPLOAD_BYTES:
                st.error("For this demo, uploads must be no larger than 1 MB.")
            else:
                try:
                    content = upload.getvalue().decode("utf-8-sig")
                except UnicodeDecodeError:
                    st.error("This file must use UTF-8 text encoding.")
    else:
        content = st.text_area(
            "Paste one JSON object per line",
            height=220,
            placeholder='{"call_id":"call-001","transcript":"Agent: ...\\nCustomer: ..."}',
        )

    if st.button("Review batch", type="primary", use_container_width=True, disabled=content is None):
        batch_text = content or ""
        if len(batch_text.encode("utf-8")) > MAX_UPLOAD_BYTES:
            st.error("For this demo, batch input must be no larger than 1 MB.")
        else:
            records, input_errors = parse_jsonl(batch_text)
            if len(records) > MAX_CALLS:
                st.error(f"This demo accepts up to {MAX_CALLS} calls in one batch.")
            elif not records:
                st.error("Add at least one JSONL record to review.")
            else:
                report = audit_records(records)
                report["input_errors"] = input_errors
                st.session_state["voiceguard_batch_report"] = report
                st.session_state["voiceguard_explanations_batch"] = {}

    report = st.session_state.get("voiceguard_batch_report")
    if report is not None:
        st.divider()
        show_report(report, report_slot="batch")

st.caption("Findings support human review; they are not a legal or compliance decision.")
