"""Measure deterministic policy rules against a small labeled corpus."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from .auditor import audit_records


def _scores(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"true_positive": tp, "false_positive": fp, "false_negative": fn,
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def evaluate(records: list[dict[str, Any]]) -> dict[str, Any]:
    report = audit_records(records)
    per_rule: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    micro = [0, 0, 0]
    exact_matches = 0
    risk_tp = risk_fp = risk_fn = 0

    for record, result in zip(records, report["results"]):
        expected = set(record.get("expected_rule_ids", []))
        predicted = {finding["rule_id"] for finding in result["findings"]}
        exact_matches += expected == predicted
        for rule_id in expected | predicted:
            tp = int(rule_id in expected and rule_id in predicted)
            fp = int(rule_id not in expected and rule_id in predicted)
            fn = int(rule_id in expected and rule_id not in predicted)
            values = per_rule[rule_id]
            values[0] += tp
            values[1] += fp
            values[2] += fn
            micro[0] += tp
            micro[1] += fp
            micro[2] += fn
        expected_risk = bool(expected)
        predicted_risk = bool(predicted)
        risk_tp += int(expected_risk and predicted_risk)
        risk_fp += int(not expected_risk and predicted_risk)
        risk_fn += int(expected_risk and not predicted_risk)

    return {
        "evaluation_cases": len(records),
        "exact_rule_set_accuracy": round(exact_matches / len(records), 4) if records else 0.0,
        "risk_classification": _scores(risk_tp, risk_fp, risk_fn),
        "rule_micro_average": _scores(*micro),
        "per_rule": {key: _scores(*values) for key, values in sorted(per_rule.items())},
        "note": "Synthetic labeled regression corpus; metrics describe only these cases and are not a production estimate.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate deterministic safety rules against labeled JSONL cases")
    parser.add_argument("--input", type=Path, default=Path("data/evaluation_calls.jsonl"))
    args = parser.parse_args(argv)
    records: list[dict[str, Any]] = []
    with args.input.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                parser.error(f"invalid JSON on line {line_number}: {exc.msg}")
            if not isinstance(record, dict) or not isinstance(record.get("expected_rule_ids"), list):
                parser.error(f"line {line_number} must be an object with expected_rule_ids")
            records.append(record)
    print(json.dumps(evaluate(records), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
