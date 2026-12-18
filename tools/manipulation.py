from .motion_validator import motion


def get_ee_pose(rt, arm):
    return rt.call("get_ee_pose", {"arm": arm}, lambda _: rt.backend.get_ee_pose(arm))


def move_ee_relative(rt, arm, delta_m):
    return motion(rt, "move_ee_relative", arm=arm, delta_m=delta_m)


def move_ee_absolute(rt, arm, pose):
    return motion(rt, "move_ee_absolute", arm=arm, pose=pose)
