def require_home(calibration, state, arm):
    """按标定的关节顺序核对归零位置。"""
    config = calibration["arms"][arm]
    target, tolerance = config["home_joints_rad"], config["home_tolerance_rad"]
    actual = state["arm_joints_rad"][arm]
    # 安全检查：起点和持瓶终点共用同一标定，缺少关节时不能只比较前几项。
    order = calibration["frames"]["joint_order"]
    if not order or not target or tolerance is None or len(target) != len(order):
        raise ValueError(f"missing home calibration for {arm}")
    if not actual or len(actual) != len(target):
        raise ValueError(f"incomplete joint feedback for {arm}")
    if not all(abs(a - b) <= tolerance for a, b in zip(actual, target)):
        raise ValueError(f"{arm} arm is outside home tolerance")


def get_ee_pose(rt, arm):
    return rt.call("get_ee_pose", {"arm": arm}, lambda _: rt.backend.get_ee_pose(arm))
