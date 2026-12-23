"""执行前一次性规划关键位姿。插值、碰撞检测和限位由控制器和校验器负责。"""
from dataclasses import dataclass

from tools.geometry import Pose, approach_and_lift


@dataclass(frozen=True)
class PickPath:
    start: Pose
    pregrasp: Pose
    grasp: Pose
    lift: Pose
    home_joints_rad: list[float]


def plan_path(start: Pose, grasp: Pose, config: dict) -> PickPath:
    """沿夹爪自身的接近方向伸出，试提时保持姿态，沿机械臂系的标定方向移动。"""
    before, lift = approach_and_lift(grasp, config)
    return PickPath(start, before, grasp, lift, config["home_joints_rad"])
