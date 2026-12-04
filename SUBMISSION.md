# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Kriti Singh
Institution & Roll Identifier: Vellore Institute of Technology | 23BAI10326
GitHub Repository Link: https://github.com/kitiozz/yubi-challenge-4  
Target Commit Hash: eb5483a980219297c52e5632c53fa7b3bd8f7fff

## 1. Problem Definition

Continuously audit autonomous voice-agent calls for policy violations and safety risks at a stated scale of 100,000 calls per day. The system must surface actionable evidence while remaining reproducible, testable, and resilient to malformed or adversarial inputs.

## 2. Solution Approach with Use Case

An evaluator supplies call transcripts as JSON Lines. The CLI validates each record, runs deterministic safety rules, optionally requests a structured AI review, and emits a machine-readable report. A supervisor can inspect flagged calls and evidence. The goal is to identify unsafe agent behavior at the stated scale of 100,000 calls per day while keeping findings explainable and failures visible. A hybrid design provides a predictable baseline with optional contextual review.

## 3. User Interface Design

The primary interface is a command-line batch audit with JSON input and output, suitable for automated pipelines. The Streamlit demo also offers Gemini or OpenAI explanations on demand, using redacted findings only; transcripts are not sent and audit results cannot be changed.

## 4. System Architecture & Technical Approach

For each call, the domain model maps a transcript to a risk level and a set of policy findings with evidence. The pipeline validates the schema, evaluates role-aware deterministic rules, optionally requests model review, then serializes a report. Speaker turns prevent caller text being attributed to the agent. Rules cover authentication-secret requests, unqualified guaranteed-return promises, failure to honor contact opt-outs, and disclosure of full sensitive identifiers; evidence redacts identifier values. AI may add structured findings but cannot remove rule findings. Records and tallies use dictionaries and sets keyed by call ID for validation, duplicate detection, and reconciliation. Regex scans are linear in transcript length per rule. A bounded `ThreadPoolExecutor` (default 16, configurable 1–128) limits concurrent AI requests; results retain input order. Standard-library components keep the local path dependency-light. Trade-off: rules are fast and reproducible but less context-aware; model review adds context at the cost of variable latency, cost, and model error.

## 5. Invariants, Concurrency & Edge Conditions

- Each accepted unique call ID produces exactly one audit result.
- Duplicate IDs and malformed rows are reported; malformed rows do not stop later records.
- Deterministic policy findings cannot be downgraded or removed by AI output.
- Missing AI credentials or AI request errors do not silently mark a call safe.
- Output totals reconcile accepted, rejected, and audited records.

The test suite covers duplicate IDs, empty or malformed fields, policy triggers, speaker attribution, sensitive-data redaction, AI errors, bounded concurrency, stable output order, and aggregate invariants. GitHub Actions runs these tests, the labeled corpus, and the sample audit on pushes and pull requests to `main`. Processing is per-call and can be sharded across independent workers; the prototype CLI is single-process.

## 6. Empirical Benchmarks & Performance Metrics

The labeled regression corpus contains 20 synthetic calls: risk-level precision, recall, and F1 were each 1.00; rule micro-precision, micro-recall, and micro-F1 were each 1.00. This small set is a regression check, not a production accuracy estimate. Benchmark command: `python run.py --benchmark --calls 100000`. On Windows 11 with Python 3.12.16, five single-process local-rule runs each processed 100,000 synthetic benign transcripts. Median elapsed time was 1.2411 s (80,571 calls/s, about 12.4 μs/call); throughput ranged from 80,385 to 80,750 calls/s. Assumptions: generated in-memory transcripts, no network/model review, one process, and no concurrent external workload. This is throughput, not an SLA; per-call p50/p95/p99 was not measured. AI latency and cost vary by provider/model.

## 7. Trade-Off Analysis & Scalability Limits

Regex matching is fast and explainable but may miss paraphrases or flag benign context. AI review adds context but brings provider latency, cost, rate limits, and model error. At 10× volume (1,000,000 calls/day), the first bottlenecks are single-process parsing/rule scans, memory if whole input and output are retained, and AI-provider throughput/quotas. Remediation: stream JSONL records, partition by call ID to a durable queue, scale stateless workers horizontally, apply provider-aware rate limits/retries, and write partitioned reports. Preserve idempotency by call ID. The CLI prototype does not yet implement this distributed deployment. Identifiable transcripts should only go to a model under an approved data-handling path.

## 8. AI Assistance Audit Log

AI tools used: OpenAI Codex with GPT-6 for implementation and review. One generated opt-out rule assumed the agent's refusal would appear before the customer's stop request. A targeted test exposed the missed violation; the rule was corrected to evaluate the request and response across turns. Review also found that scanning an undifferentiated transcript could attribute a caller's password request to the agent. The parser now evaluates speaker turns, with regression cases for that false positive, negated warnings, and honored opt-outs.
