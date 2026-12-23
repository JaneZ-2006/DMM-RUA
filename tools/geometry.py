import math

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


def _relative_rotation(start, goal):
    delta = [[sum(a * b for a, b in zip(row[:3], col[:3])) for col in start[:3]]
             for row in goal[:3]]
    axis = [delta[2][1] - delta[1][2], delta[0][2] - delta[2][0], delta[1][0] - delta[0][1]]
    length = math.hypot(*axis)
    angle = math.atan2(length, sum(delta[i][i] for i in range(3)) - 1)
    if length < 1e-10 and angle > math.pi / 2:
        # 旋转 180° 时反对称部分为零，从 R + I 中提取旋转轴。
        i = max(range(3), key=lambda k: delta[k][k])
        axis = delta[i][:]
        axis[i] += 1
    return axis, angle


def position_distance(start: Pose, goal: Pose) -> float:
    return math.dist([row[3] for row in start[:3]], [row[3] for row in goal[:3]])


def pose_error(start: Pose, goal: Pose):
    """返回平移距离和相对旋转的最短转角。"""
    return position_distance(start, goal), _relative_rotation(start, goal)[1]


def _rotate_toward(start, axis, angle):
    """沿相对旋转轴前进 angle 弧度，避免线性混合旋转矩阵。"""
    length = math.hypot(*axis)
    x, y, z = unit = [v / length for v in axis]
    skew = [[0, -z, y], [z, 0, -x], [-y, x, 0]]
    c, s = math.cos(angle), math.sin(angle)
    step = [[c * (i == j) + s * skew[i][j] + (1 - c) * unit[i] * unit[j]
             for j in range(3)] for i in range(3)]
    return [[sum(row[k] * start[k][j] for k in range(3)) for j in range(3)] for row in step]


def pose_step(start: Pose, goal: Pose, max_step_m, max_rotation_rad):
    """只计算下一步，平移和旋转使用相同的进度比例。"""
    distance, angle = pose_error(start, goal)
    scale = max(distance / max_step_m, angle / max_rotation_rad)
    if scale <= 1 + 1e-12:
        return goal, True
    if angle > 1e-10:
        axis, _ = _relative_rotation(start, goal)
        rotation = _rotate_toward(start, axis, angle / scale)
    else:
        rotation = [row[:3] for row in start[:3]]
    for i, row in enumerate(rotation):
        row.append(start[i][3] + (goal[i][3] - start[i][3]) / scale)
    return rotation + [[0, 0, 0, 1]], False
