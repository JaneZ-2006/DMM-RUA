from math import isfinite

from runtime.stage_result import Halt


def volume_interval(state):
    value, error = state.get("volume_mL"), state.get("volume_error_mL")
    for number in (value, error):
        if type(number) not in (int, float) or not isfinite(number) or number < 0:
            raise Halt("invalid volume or uncertainty")
    return max(0, value - error), value + error


def band(interval, target):
    worst = max(abs(endpoint - target) for endpoint in interval)
    for threshold in (5, 10, 20, 30):
        if worst * 100 <= target * threshold:
            return threshold
    return 100


def choose_increment(interval, target, profiles):
    # Below the scoring range allow coarse progress without crossing the target.
    current_band = band(interval, target)
    choices = []
    for profile in profiles:
        low, high = profile["range_mL"]
        if not (0 < low <= high and isfinite(high)):
            raise Halt("invalid calibrated increment")
        predicted = interval[0] + low, interval[1] + high
        coarse = current_band == 100 and predicted[1] <= target
        if coarse or band(predicted, target) < current_band:
            worst = max(abs(value - target) for value in predicted)
            choices.append((worst, profile["id"]))
    return min(choices)[1] if choices else None
