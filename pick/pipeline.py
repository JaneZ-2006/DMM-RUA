from .arm import HeldBottle, PickArm
from .planner import PickPath


def pick_and_home(arm: PickArm, path: PickPath) -> HeldBottle:
    """从空爪零位出发，抓起瓶子，保持夹持回到零位。"""
    arm.open_gripper(path)
    arm.move_to("pregrasp", path.pregrasp)
    arm.move_to("grasp", path.grasp)
    arm.close_gripper()
    arm.move_to("lift", path.lift)
    return arm.return_home_holding(path.home_joints_rad)
