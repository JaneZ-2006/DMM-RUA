"""生成抓取参考位姿。接近过程中根据同一瓶子的最新观测更新目标。"""
from dataclasses import dataclass

from tools.geometry import Pose, approach_and_lift, position_distance


@dataclass(frozen=True)
class PickPath:
    start: Pose
    pregrasp: Pose
    grasp: Pose
    lift: Pose
    home_joints_rad: list[float]


def approach_step_m(start: Pose, grasp: Pose, limits: dict) -> float:
    """用实测末端到闭爪目标的距离调节步长，跨过预抓取点时沿用同一尺度。"""
    remaining = position_distance(start, grasp)
    step = max(limits["fine_step_m"], remaining * limits["approach_fraction"])
    return min(step, limits["max_step_m"])


def plan_path(start: Pose, grasp: Pose, config: dict) -> PickPath:
    """沿夹爪自身的接近方向伸出，试提时保持姿态，沿机械臂系的标定方向移动。"""
    before, lift = approach_and_lift(grasp, config)
    return PickPath(start, before, grasp, lift, config["home_joints_rad"])
