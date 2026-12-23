"""根据最新桌面目标和夹持关系计算放瓶参考位姿。"""
from dataclasses import dataclass

from tools.geometry import Pose, approach_and_lift, bottle_to_ee


@dataclass(frozen=True)
class PlacePath:
    start: Pose
    above: Pose
    lower: Pose
    retreat: Pose
    home_joints_rad: list[float]


def plan_path(start: Pose, goal: Pose, grip: Pose, config: dict) -> PlacePath:
    lower = bottle_to_ee(goal, grip)
    retreat, above = approach_and_lift(lower, config)
    return PlacePath(start, above, lower, retreat, config["home_joints_rad"])
