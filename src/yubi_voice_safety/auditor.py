from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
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
    in_flight: dict[Future[list[Finding]], int] = {}

    def settle(future: Future[list[Finding]], index: int) -> None:
        result = results[index]
        try:
            result.findings.extend(future.result())
        except AIReviewError as exc:
            result.errors.append(str(exc))
        except Exception as exc:  # Fail closed for unexpected adapter failures.
            result.errors.append(f"AI review failed: {type(exc).__name__}: {exc}")
        result.status = "review_required" if result.findings or result.errors else "clear"

    def process(executor: ThreadPoolExecutor | None) -> None:
        nonlocal malformed
        for row_number, record in enumerate(records, start=1):
            result = _audit_record(record, row_number, seen)
            results.append(result)
            if result.status == "error":
                malformed += 1
                continue
            result.status = "review_required" if result.findings else "clear"
            if executor is None:
                continue
            future = executor.submit(ai_reviewer, record["transcript"], result.call_id)
            in_flight[future] = len(results) - 1
            # Keep at most `ai_workers` requests in flight; a slow call does not hold up the rest.
            while len(in_flight) >= ai_workers:
                done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                for finished in done:
                    settle(finished, in_flight.pop(finished))
        for finished in list(in_flight):
            settle(finished, in_flight.pop(finished))

    if use_ai:
        with ThreadPoolExecutor(max_workers=ai_workers, thread_name_prefix="voiceguard-ai") as executor:
            process(executor)
    else:
        process(None)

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
    _check_invariants(report, results)
    return report


def _check_invariants(report: dict[str, Any], results: list[AuditResult]) -> None:
    """Fail loudly if the report is inconsistent. Unlike `assert`, this survives `python -O`."""
    summary = report["summary"]
    problems: list[str] = []
    if summary["rows_received"] != len(results) or len(report["results"]) != len(results):
        problems.append("every received row must produce exactly one result")
    if summary["rows_received"] != summary["audited"] + summary["malformed_or_duplicate"]:
        problems.append("received rows must equal audited plus malformed or duplicate rows")
    if summary["audited"] != summary["clear"] + summary["flagged_for_review"]:
        problems.append("audited calls must be either clear or flagged for review")
    if any(item.status not in {"clear", "review_required", "error"} for item in results):
        problems.append("a result was left in an unfinished status")
    if any(item.status == "clear" and (item.findings or item.errors) for item in results):
        problems.append("a call with findings or errors was marked clear")
    if problems:
        raise RuntimeError("audit invariant violated: " + "; ".join(problems))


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
