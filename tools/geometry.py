Pose = list[list[float]]  # 4×4 齐次变换，平移单位 m


def ee_position(target, rotation, offset):
    if any(len(vector) != 3 for vector in (target, rotation, offset, *rotation)):
        raise ValueError("expected 3D vectors and 3x3 rotation")
    return [s - sum(a * b for a, b in zip(row, offset))
            for s, row in zip(target, rotation)]


def bottle_to_ee(goal, grip):
    """T_arm_ee = T_arm_bottle_goal · inverse(T_ee_bottle)，使用当前持瓶关系。"""
    rotation = [[sum(a * b for a, b in zip(row[:3], axis[:3])) for axis in grip[:3]]
                for row in goal[:3]]
    xyz = ee_position([row[3] for row in goal[:3]], rotation, [row[3] for row in grip[:3]])
    return [row + [value] for row, value in zip(rotation, xyz)] + [[0, 0, 0, 1]]


def approach_and_lift(pose, config):
    """在夹持位姿两侧计算水平接近点和上方提起点，保持末端朝向。"""
    rotation = [row[:3] for row in pose[:3]]
    position = [row[3] for row in pose[:3]]
    before = ee_position(position, rotation, config["approach_ee_m"])
    lift = [position[i] + config["lift_arm_m"][i] for i in range(3)]

    def at(xyz):
        return [row + [value] for row, value in zip(rotation, xyz)] + [pose[3][:]]

    return at(before), at(lift)
