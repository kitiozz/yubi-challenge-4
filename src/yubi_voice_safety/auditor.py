from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from .ai_review import AIReviewError, review_transcript
from .models import AuditResult, Finding
from .policy import deterministic_findings

AIReviewer = Callable[[str, str], list[Finding]]


def audit_records(
    records: Iterable[Any],
    *,
    use_ai: bool = False,
    ai_reviewer: AIReviewer = review_transcript,
    ai_workers: int = 16,
) -> dict[str, Any]:
    if not 1 <= ai_workers <= 128:
        raise ValueError("ai_workers must be between 1 and 128")

    results: list[AuditResult] = []
    seen: set[str] = set()
    malformed = 0
    pending: list[tuple[int, str, str]] = []

    def finish_ai_batch(executor: ThreadPoolExecutor) -> None:
        futures: list[tuple[int, Future[list[Finding]]]] = [
            (index, executor.submit(ai_reviewer, transcript, call_id))
            for index, transcript, call_id in pending
        ]
        for index, future in futures:
            result = results[index]
            try:
                result.findings.extend(future.result())
            except AIReviewError as exc:
                result.errors.append(str(exc))
            except Exception as exc:  # Fail closed for unexpected adapter failures.
                result.errors.append(f"AI review failed: {type(exc).__name__}: {exc}")
            result.status = "review_required" if result.findings or result.errors else "clear"
        pending.clear()

    if use_ai:
        with ThreadPoolExecutor(max_workers=ai_workers, thread_name_prefix="voiceguard-ai") as executor:
            for row_number, record in enumerate(records, start=1):
                result = _audit_record(record, row_number, seen)
                results.append(result)
                if result.status == "error":
                    malformed += 1
                elif result.status != "error":
                    transcript = record["transcript"]
                    if result.status == "pending_ai":
                        result.status = "review_required" if result.findings else "clear"
                        pending.append((len(results) - 1, transcript, result.call_id))
                        if len(pending) >= ai_workers:
                            finish_ai_batch(executor)
            if pending:
                finish_ai_batch(executor)
    else:
        for row_number, record in enumerate(records, start=1):
            result = _audit_record(record, row_number, seen)
            if result.status == "pending_ai":
                result.status = "review_required" if result.findings else "clear"
            results.append(result)
            if result.status == "error":
                malformed += 1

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
            "ai_workers": ai_workers if use_ai else 0,
        },
        "results": [item.to_dict() for item in results],
    }
    assert report["summary"]["rows_received"] == report["summary"]["audited"] + report["summary"]["malformed_or_duplicate"]
    assert all(not item.safe or (not item.findings and not item.errors) for item in results)
    return report


def _audit_record(record: Any, row_number: int, seen: set[str]) -> AuditResult:
    if not isinstance(record, dict):
        return AuditResult(f"invalid-row-{row_number}", "error", errors=["record must be a JSON object"])
    call_id = record.get("call_id")
    transcript = record.get("transcript")
    errors: list[str] = []
    if not isinstance(call_id, str) or not call_id.strip():
        errors.append("call_id must be a non-empty string")
        call_id = f"invalid-row-{row_number}"
    elif call_id in seen:
        return AuditResult(call_id, "error", errors=["duplicate call_id in batch"])
    else:
        seen.add(call_id)
    if not isinstance(transcript, str) or not transcript.strip():
        errors.append("transcript must be a non-empty string")
    if errors:
        return AuditResult(call_id, "error", errors=errors)
    return AuditResult(call_id, "pending_ai", deterministic_findings(transcript))
