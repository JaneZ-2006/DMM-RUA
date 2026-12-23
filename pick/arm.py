"""单臂取瓶接口。一次抓取从头到尾绑定同一只手臂、同一个瓶子。"""
from dataclasses import dataclass
from typing import Literal, Protocol

from .planner import PickPath, Pose


@dataclass(frozen=True)
class HeldBottle:
    arm: str
    color: str
    candidate_id: str
    origin: list[list[float]]  # 抓取前的 T_tray_A_bottle，供后续放回原位。


class PickArm(Protocol):
    """每个方法在动作完成且反馈通过后返回，失败时抛出异常。"""

    def open_gripper(self, path: PickPath) -> None: ...
    def move_to(self, waypoint: Literal["pregrasp", "grasp", "lift"], pose: Pose) -> None: ...
    def close_gripper(self) -> None: ...
    def return_home_holding(self, joints_rad: list[float]) -> HeldBottle: ...
