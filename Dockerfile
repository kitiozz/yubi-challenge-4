FROM python:3.12.16-slim-bookworm
WORKDIR /app
COPY src ./src
COPY run.py ./run.py
COPY data ./data
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "run.py", "--input", "data/sample_calls.jsonl", "--output", "reports/sample_audit.json"]
