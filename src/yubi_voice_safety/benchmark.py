import argparse
import json
import platform
import statistics
import time

from .auditor import audit_records


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure local audit throughput")
    parser.add_argument("--calls", type=int, default=100000)
    args = parser.parse_args()
    if args.calls < 1:
        parser.error("--calls must be positive")
    records = ({"call_id": f"bench-{i}", "transcript": "Agent: How may I help you today? Customer: I need account information."} for i in range(args.calls))
    started = time.perf_counter()
    report = audit_records(records)
    elapsed = time.perf_counter() - started
    print(json.dumps({
        "calls": args.calls,
        "seconds": round(elapsed, 4),
        "calls_per_second": round(args.calls / elapsed, 2),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "note": "Synthetic single-process local-rule benchmark; not a production SLA.",
    }, indent=2))
    assert report["summary"]["audited"] == args.calls
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
