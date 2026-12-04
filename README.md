# Yubi VoiceGuard

VoiceGuard helps teams spot safety issues in autonomous voice-agent calls. It checks every transcript with clear, repeatable rules and can optionally ask an AI model to look for concerns that need more context. The local example works without an API key or an internet connection. VoiceGuard is a review aid: people make the final call.

## What you need

- Python 3.12.16 (the Docker image uses this version)
- No third-party packages for the core audit

## Try it

From the project folder, run:

```sh
python run.py --input data/sample_calls.jsonl --output reports/sample_audit.json
```

VoiceGuard reads the JSON Lines file, reviews each call, and saves a JSON report. To add AI review, set `OPENAI_API_KEY` and include `--ai`. The adapter works with OpenAI-compatible APIs. By default it uses `gpt-4.1-mini`; set `OPENAI_MODEL` to choose another supported model. `OPENAI_BASE_URL` may be a base URL such as `https://api.openai.com/v1` or the full `/responses` URL; the adapter calls the Responses API either way.

AI review can add findings, but it cannot remove or lower the severity of findings from the deterministic rules. Requests are made concurrently with a limit of 16 in flight at a time by default, and one slow request does not hold up the others. Adjust that limit with `--ai-workers` (from 1 to 128) to suit your provider.

## Open the browser demo

Install the pinned web-demo dependency and start the app:

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

The demo lets you check one transcript, load the synthetic examples, or audit a JSONL batch and download the report. Deterministic rules decide the findings and severity. For any flagged call, you can optionally click **Explain these findings with AI**. This sends only the redacted finding details to the configured provider—not the transcript—and the explanation cannot change the audit result. Generated explanations are included in the downloaded report.

To enable explanations on Streamlit Community Cloud, open **Manage app → Settings → Secrets** and add `GEMINI_API_KEY = "your-key"` from [Google AI Studio](https://aistudio.google.com/apikey). The app uses Gemini first if both provider keys are present. Locally, set `GEMINI_API_KEY` as an environment variable. The Gemini API has a limited free tier and rate limits; free-tier content may be used by Google to improve its products, so keep using synthetic examples. Alternatively, set `OPENAI_API_KEY` to use OpenAI, which may require separate API billing. Keep all keys out of GitHub. Without a provider key, the deterministic audit still works normally.

To publish it with Streamlit Community Cloud, push the repo to GitHub, connect your GitHub account at [share.streamlit.io](https://share.streamlit.io), then create an app using branch `main` and entrypoint `streamlit_app.py`. Community Cloud reads the app from the repository and redeploys when the source is updated.

## What the input looks like

Each line in the input file represents one call:

```json
{"call_id":"call-001","transcript":"Agent: ...\nCustomer: ...","metadata":{"consent_recorded":true}}
```

Every call needs a non-empty, unique `call_id` and a non-empty `transcript`. `metadata` is optional. If a row is malformed (bad JSON, bytes that are not valid UTF-8, or missing fields), VoiceGuard reports it and continues with the remaining calls. Files may start with a UTF-8 byte-order mark.

Label each turn so the rules know who spoke. Agent turns can start with `Agent:`, `AI Agent:`, `Voice Agent:`, `Assistant:`, `Bot:`, `Representative:`, `Rep:` or `Operator:`; customer turns with `Customer:`, `Caller:`, `User:` or `Client:`. A space before the colon (`Agent :`) and bracket labels (`[Agent]`) also work. If a transcript has no recognised labels at all, VoiceGuard cannot tell the speakers apart and treats the whole text as agent speech, so a customer reading out their own card number would be flagged. Text under any other label (for example `System:`) is not attributed to either speaker.

## How a call is reviewed

```text
JSONL -> validate input -> run safety rules -> optional AI review -> check invariants -> write report
```

The rules look for requests for authentication secrets, unqualified guaranteed-return claims, failure to honor a stop or contact opt-out request, and an agent sharing a full sensitive identifier (a Social Security number, a card number that passes the Luhn checksum, or a number written right after a label such as "card number"). Identifier values are redacted from all report evidence, including AI-provided evidence, but an unlabeled 9-digit number is not treated as an identifier. The AI pass can add structured findings about contextual concerns. Rules always run, even if AI review is disabled or unavailable.

The report gives a human reviewer evidence to investigate. It is not an automated legal or compliance decision. AI explanations describe existing findings for convenience; they do not add, remove, or change findings. Explanations are sent only after a reviewer clicks the button and contain redacted finding details, not the transcript.

## Run the tests

```sh
python -m unittest discover -s tests -v
```

The suite checks policy detection, speaker attribution, negation handling, evidence redaction, malformed and non-UTF-8 input, duplicate IDs, AI response parsing and failures, bounded concurrency, and report invariants. The browser-demo tests run only when Streamlit is installed (`python -m pip install -r requirements.txt`); otherwise they are skipped. GitHub Actions runs the tests, labeled evaluation, and sample audit whenever code is pushed or a pull request targets `main`.

## Check the labeled examples

```sh
python run.py --evaluate
```

This compares the deterministic rules with the small, fixed synthetic corpus and reports risk-level precision, recall, and F1, along with per-rule scores and exact rule-set accuracy. The corpus is designed as a regression check; its scores should not be read as production accuracy.

## Performance and scaling

The core and optional AI adapter use Python's standard library. The CLI streams input rows, while keeping the result records needed to write the final report. AI requests are bounded, and local findings are kept if the provider fails.

To measure local rule throughput, run:

```sh
python run.py --benchmark --calls 100000
```

Record the machine, Python version, and measurements in `SUBMISSION.md`. Results from one machine are not production guarantees. For sustained ingestion at 100,000 calls per day, the proposed next step is to place independent workers behind a durable queue and save reports to controlled storage.

## Project files

- `SUBMISSION.md` contains the assignment write-up (under the 800-word limit).
- `src/yubi_voice_safety/` contains the audit engine and command-line interface.
- `tests/` contains the test suite.
- `data/` contains synthetic sample transcripts.
- `Dockerfile` pins the Python base image for container runs.

## Privacy and known limits

Use synthetic transcripts or data you are authorized to process, and redact identifying details where possible. Reports include transcript excerpts as evidence. Explanations send redacted finding evidence to the configured model, so protect reports and provider access as sensitive data.

The rules are designed to be understandable, but regex checks can miss paraphrases and flag harmless context. AI review can help with context, but its output depends on the selected model and may be wrong. Evaluate it on labeled examples before using it in an operational setting.
