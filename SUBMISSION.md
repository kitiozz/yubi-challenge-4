# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: [Full Name]  
Institution & Roll Identifier: [College Name | Roll Number]  
GitHub Repository Link: https://github.com/kitiozz/yubi-challenge-4  
Target Commit Hash: 4f59a9616cfdeb3695b262a7df1af37c3dcb3aa3

## 1. Problem Definition

Continuously audit autonomous voice-agent calls for policy violations and safety risks at a stated scale of 100,000 calls per day. The system must surface actionable evidence while remaining reproducible, testable, and resilient to malformed or adversarial inputs.

## 2. Solution Approach with Use Case

An evaluator supplies call transcripts as JSON Lines. The CLI validates each record, runs deterministic safety rules, optionally requests a structured AI review, and emits a machine-readable report. A supervisor can inspect flagged calls and evidence. This hybrid approach gives predictable baseline checks while allowing contextual AI review.

## 3. User Interface Design

The initial interface is a command-line batch audit with JSON input and output, suitable for automated pipelines. A dashboard is outside this prototype's scope.

## 4. System Architecture & Technical Approach

The pipeline separates schema validation, rule evaluation, optional model review, and report serialization. Deterministic rules identify requests for authentication secrets, unqualified guaranteed-return promises, and refusal to honor a contact opt-out. The AI adapter returns additional structured findings; its output cannot remove deterministic findings. Python standard-library components keep the baseline reproducible and dependency-light.

## 5. Invariants, Concurrency & Edge Conditions

- Each accepted unique call ID produces exactly one audit result.
- Duplicate IDs and malformed rows are reported; malformed rows do not stop later records.
- Deterministic policy findings cannot be downgraded or removed by AI output.
- Missing AI credentials or AI request errors do not silently mark a call safe.
- Output totals reconcile accepted, rejected, and audited records.

The test suite covers duplicate IDs, empty or malformed fields, policy triggers, AI errors, and aggregate invariants. Processing is per-call and can be sharded across independent workers; the prototype CLI is single-process.

## 6. Empirical Benchmarks & Performance Metrics

Benchmark command: `python run.py --benchmark --calls 100000`. Across five synthetic single-process runs on Windows 11, Python 3.12.16, each processed 100,000 benign transcripts. Median elapsed time was 3.3314 seconds (30,018 calls/second; about 33.3 microseconds per call); observed throughput ranged from 28,106 to 31,095 calls/second. This is a local-rule throughput result, not an SLA; no p50/p95/p99 latency distribution was measured. AI-enabled latency and cost depend on provider/model and should be reported separately.

## 7. Trade-Off Analysis & Scalability Limits

Transparent regex rules are fast and explainable but miss paraphrases and may flag benign context. AI review improves contextual coverage but adds variable latency, cost, and model error. At 10x volume, use a durable queue, horizontally scaled stateless workers, batch/model rate controls, and partitioned report storage; preserve idempotency by call ID. Do not send identifiable transcripts to a model without an approved data-handling path.

## 8. AI Assistance Audit Log

Tools used: OpenAI Codex (GPT-6) for implementation assistance. An initial generated opt-out rule assumed the agent's refusal would appear before the customer's stop request. The sample transcript places the customer's request first, so a targeted test exposed the missed violation. The rule was updated to detect either order, and the test now covers that case. An initial secret detector also matched any mention of a password; review narrowed it to solicitation language to reduce obvious false positives.
