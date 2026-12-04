import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_voice_safety.evaluation import evaluate


class EvaluationTests(unittest.TestCase):
    def test_labeled_regression_corpus_metrics_are_reported(self):
        dataset = Path(__file__).resolve().parents[1] / "data" / "evaluation_calls.jsonl"
        import json

        records = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
        result = evaluate(records)
        self.assertEqual(16, result["evaluation_cases"])
        self.assertEqual(1.0, result["risk_classification"]["recall"])
        self.assertEqual(1.0, result["rule_micro_average"]["recall"])


if __name__ == "__main__":
    unittest.main()
