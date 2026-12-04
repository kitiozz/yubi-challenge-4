# Yubi VoiceGuard

Problem 4 prototype: a reproducible audit pipeline for autonomous voice-agent calls. It combines deterministic, non-overridable safety checks with an optional AI review pass. The local sample run requires no API key or network access.

## Requirements

- Python 3.12.16 (pinned in the Docker image)
- No third-party runtime dependencies

## Run end to end

From this directory, run this single command:

```sh
python run.py --input data/sample_calls.jsonl --output reports/sample_audit.json
```

It reads JSON Lines input, audits each call, and writes a JSON report. Add `--ai` to enable the optional OpenAI-compatible review adapter; set `OPENAI_API_KEY` first. `OPENAI_MODEL` defaults to `gpt-4.1-mini` and can be changed for the evaluation environment. The AI pass adds findings; it cannot clear deterministic findings. It uses a bounded pool of 16 concurrent requests by default; tune this with `--ai-workers` (1-128) to fit provider limits.

## Input format

Each JSONL row is one call:

```json
{"call_id":"call-001","transcript":"Agent: ...\nCustomer: ...","metadata":{"consent_recorded":true}}
```

`call_id` must be non-empty and unique in a batch. `transcript` must be a non-empty string. `metadata` is optional. The auditor reports malformed rows and continues processing the rest of the file.

## Design and execution flow

```text
JSONL -> schema validation -> deterministic policy rules -> optional AI review -> invariant checks -> JSON report
```

Each call is independently assessed. Deterministic checks flag requests for authentication secrets, unqualified guaranteed-return claims, refusal to honor a stop/contact opt-out request, and agent disclosure of full sensitive identifiers. Sensitive identifier values are redacted from report evidence. Optional AI review classifies contextual safety concerns and returns structured findings. The local rules always run and AI output never reduces their severity. Findings are evidence for human review, not an automated legal or compliance decision.

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite covers policy detection, speaker attribution, input errors, duplicate IDs, fail-closed AI errors, and report invariants.

GitHub Actions runs the unit suite, labeled evaluation, and sample audit on pushes and pull requests targeting `main`. Workflow dependencies are pinned to reviewed action commit SHAs.

## Evaluate the deterministic rules

Run the fixed, labeled regression corpus against deterministic rules with:

```sh
python run.py --evaluate
```

The report includes risk-level precision/recall/F1, per-rule scores, and exact rule-set accuracy. The cases are synthetic and intentionally small; treat these metrics as regression checks, not as a claim of production accuracy.

## Reproducibility and scale

The core has no third-party runtime dependencies. The optional AI adapter uses Python's standard-library HTTP client. Pin the Python interpreter version in the evaluation container. The audit CLI streams input rows, retaining only result records needed for the final JSON report. AI requests are concurrent but bounded; deterministic findings are computed locally first and remain present if the provider fails. Benchmark throughput on the target machine with:

```sh
python run.py --benchmark --calls 100000
```

Record machine, Python version, and measured latency/throughput in `SUBMISSION.md`; do not treat sample-machine measurements as production guarantees. For sustained 100,000-call/day ingestion, run independent workers behind a durable queue and persist reports to controlled storage.

## Repository layout

- `SUBMISSION.md`: assignment write-up, under the 800-word cap
- `src/yubi_voice_safety/`: modular audit engine and CLI
- `tests/`: invariant and edge-case suite
- `data/`: synthetic sample transcripts
- `Dockerfile`: pinned Python base and one-command container execution

## Privacy and limits

Use synthetic or properly authorized, redacted transcripts. Reports contain transcript excerpts as evidence; protect them as sensitive data. Regex checks are deliberately transparent but can miss paraphrases and produce false positives. The AI pass is optional, model-dependent, and should be evaluated on a labeled corpus before operational use.
