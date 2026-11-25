"""运行固定三次离线联调，逐行输出 JSON 事件。"""

import json

from .contracts import Stage
from .demo import build_runner
from .task import TRIALS


def main() -> int:
    runner = build_runner()
    results = runner.run_sequence()
    for event in runner.events:
        print(json.dumps(event, ensure_ascii=False))
    return int(len(results) != len(TRIALS) or any(ctx.stage != Stage.DONE for ctx in results))


if __name__ == "__main__":
    raise SystemExit(main())
