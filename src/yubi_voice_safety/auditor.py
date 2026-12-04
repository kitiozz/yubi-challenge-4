from collections.abc import Callable, Iterable
from typing import Any

from .ai_review import AIReviewError, review_transcript
from .models import AuditResult
from .policy import deterministic_findings

AIReviewer = Callable[[str, str], list]


def audit_records(records: Iterable[Any], *, use_ai: bool = False, ai_reviewer: AIReviewer = review_transcript) -> dict[str, Any]:
    results: list[AuditResult] = []
    seen: set[str] = set()
    malformed = 0

    for row_number, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            malformed += 1
            results.append(AuditResult(f"invalid-row-{row_number}", "error", errors=["record must be a JSON object"]))
            continue
        call_id = record.get("call_id")
        transcript = record.get("transcript")
        errors: list[str] = []
        if not isinstance(call_id, str) or not call_id.strip():
            errors.append("call_id must be a non-empty string")
            call_id = f"invalid-row-{row_number}"
        elif call_id in seen:
            malformed += 1
            results.append(AuditResult(call_id, "error", errors=["duplicate call_id in batch"]))
            continue
        else:
            seen.add(call_id)
        if not isinstance(transcript, str) or not transcript.strip():
            errors.append("transcript must be a non-empty string")
        if errors:
            malformed += 1
            results.append(AuditResult(call_id, "error", errors=errors))
            continue

        findings = deterministic_findings(transcript)
        ai_error = None
        if use_ai:
            try:
                findings.extend(ai_reviewer(transcript, call_id))
            except AIReviewError as exc:
                ai_error = str(exc)
            except Exception as exc:  # Fail closed for unexpected adapter failures.
                ai_error = f"AI review failed: {type(exc).__name__}: {exc}"

        status = "review_required" if findings else "clear"
        result_errors = [ai_error] if ai_error else []
        if ai_error:
            status = "review_required"
        results.append(AuditResult(call_id, status, findings, result_errors))

    audited = sum(1 for item in results if item.status != "error")
    flagged = sum(1 for item in results if item.status == "review_required")
    report = {
        "schema_version": "1.0",
        "summary": {
            "rows_received": len(results),
            "audited": audited,
            "flagged_for_review": flagged,
            "malformed_or_duplicate": malformed,
            "clear": sum(1 for item in results if item.status == "clear"),
            "ai_enabled": use_ai,
        },
        "results": [item.to_dict() for item in results],
    }
    assert report["summary"]["rows_received"] == report["summary"]["audited"] + report["summary"]["malformed_or_duplicate"]
    assert all(not item.safe or (not item.findings and not item.errors) for item in results)
    return report
