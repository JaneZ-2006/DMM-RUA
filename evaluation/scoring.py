import json
import sys
from decimal import Decimal

from tools.runtime import TARGETS


def score(trial, color, volume_ml, grasp, moved, poured, stable, returned):
    expected, target = TARGETS[trial]
    flags = (grasp, moved, poured, stable, returned)
    if not all(isinstance(value, bool) for value in flags):
        raise ValueError("process evidence must use booleans")
    volume = Decimal(str(volume_ml))
    if not volume.is_finite() or volume < 0:
        raise ValueError("invalid cylinder reading")
    error = abs(volume - target) * 100
    bands = [(5, 30), (10, 24), (20, 18), (30, 8)]
    points = next((p for limit, p in bands if error <= target * limit), 0)
    process = 7 * grasp + 7 * moved + 9 * poured + 3 * stable + 4 * (stable and returned)
    result = dict(color=20 if color == expected else 0,
                  volume=points if color == expected else 0, process=process)
    return dict(**result, total=sum(result.values()))


if __name__ == "__main__":
    trials = json.load(sys.stdin, parse_float=Decimal)
    if [row["trial"] for row in trials] != [1, 2, 3]:
        raise ValueError("expected trials 1, 2, 3")
    scores = [score(**row) for row in trials]
    print(json.dumps(dict(scores=scores, average=sum(s["total"] for s in scores) / 3)))
