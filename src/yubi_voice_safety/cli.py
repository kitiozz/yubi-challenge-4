import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .auditor import audit_records


def read_jsonl(path: Path, errors: list[str]) -> Iterator[Any]:
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"line {line_number}: invalid JSON: {exc.msg}")
                yield None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit voice-agent call transcripts for safety risks")
    parser.add_argument("--input", required=True, type=Path, help="Input JSON Lines file")
    parser.add_argument("--output", required=True, type=Path, help="Output JSON report")
    parser.add_argument("--ai", action="store_true", help="Enable optional AI review (requires OPENAI_API_KEY)")
    parser.add_argument("--ai-workers", type=int, default=16, help="Maximum concurrent AI reviews (default: 16)")
    args = parser.parse_args(argv)
    if not 1 <= args.ai_workers <= 128:
        parser.error("--ai-workers must be between 1 and 128")
    parse_errors: list[str] = []
    try:
        records = read_jsonl(args.input, parse_errors)
        report = audit_records(records, use_ai=args.ai, ai_workers=args.ai_workers)
    except OSError as exc:
        print(f"Cannot read input: {exc}", file=sys.stderr)
        return 2
    report["input_errors"] = parse_errors
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"Cannot write output: {exc}", file=sys.stderr)
        return 2
    summary = report["summary"]
    print(f"Audited {summary['audited']} calls; {summary['flagged_for_review']} need review; {summary['malformed_or_duplicate']} malformed or duplicate.")
    return 0
