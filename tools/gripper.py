from .motion_validator import motion


def open_gripper(rt, arm):
    return motion(rt, "open_gripper", arm=arm)


def close_gripper(rt, arm):
    return motion(rt, "close_gripper", arm=arm)
