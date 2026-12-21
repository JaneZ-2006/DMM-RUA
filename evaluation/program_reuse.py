import json
from collections import Counter


def summarize(events):
    results = [e["result"] for e in events if e["action"] == "stage_result"]
    reused = sum(r["reused"] for r in results)
    return dict(attempts=len(results), statuses=dict(Counter(r["status"] for r in results)),
                reused=reused, reuse_rate=reused / len(results) if results else None,
                stage_seconds=sum(r["elapsed_s"] for r in results))


if __name__ == "__main__":
    with open("runtime/history.jsonl") as log:
        print(json.dumps(summarize(map(json.loads, log))))
