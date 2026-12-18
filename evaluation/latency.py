import json
from pathlib import Path
from statistics import mean


def summarize(events):
    groups = {}
    for event in events:
        groups.setdefault(event["action"], []).append(event)
    for action, rows in groups.items():
        times = [row["duration_s"] for row in rows]
        yield dict(action=action, calls=len(rows), mean_s=mean(times), max_s=max(times),
                   exceptions=sum(row["exception"] is not None for row in rows),
                   confirmations=sum(row["human_confirmation"] for row in rows))


if __name__ == "__main__":
    with Path("runtime/history.jsonl").open() as log:
        print(json.dumps(list(summarize(map(json.loads, log)))))
