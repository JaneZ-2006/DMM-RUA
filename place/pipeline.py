from .arm import PlaceArm
from .planner import PlacePath


def place_and_home(arm: PlaceArm, path: PlacePath):
    """从持瓶零位出发，放稳、松爪、退离，再空爪归零。"""
    arm.move_above(path)
    arm.lower(path.lower)
    arm.release()
    arm.retreat(path.retreat)
    arm.return_home_empty(path.home_joints_rad)
