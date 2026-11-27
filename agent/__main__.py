"""运行离线联调，逐行输出 JSON 事件。"""

import argparse
import json

from .contracts import Stage
from .demo import build_runner
from .task import TRIALS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pick-only", type=int, choices=[trial.number for trial in TRIALS],
                        metavar="试次编号", help="只演示指定试次的抓瓶阶段")
    args = parser.parse_args()
    runner = build_runner()
    trials = TRIALS
    if args.pick_only is None:
        results = runner.run_sequence()
    else:
        trial = TRIALS[args.pick_only - 1]
        trials = (trial,)
        results = []
        if runner.reset_ready(trial):
            results.append(runner.run_trial(trial, pick_only=True))
    for event in runner.events:
        print(json.dumps(event, ensure_ascii=False))
    return int(len(results) != len(trials) or any(ctx.stage != Stage.DONE for ctx in results))


if __name__ == "__main__":
    raise SystemExit(main())
