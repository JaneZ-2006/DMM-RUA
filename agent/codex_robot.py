"""为 Codex 提供量子一号 Pro 的观测和单步动作接口。"""

import argparse
import json
import sys
from contextlib import contextmanager
from datetime import datetime
from math import dist, isfinite, radians
from numbers import Real
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from .quantum_arm import read_arm_observation


JOINT_STEP = radians(5)
POSE_STEP = 0.02


class Console:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.opener = build_opener(ProxyHandler({}))
        self.token = None

    def request(self, path, payload=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["x-control-token"] = self.token
        data = None if payload is None else json.dumps(payload, allow_nan=False).encode()
        try:
            with self.opener.open(Request(self.url + path, data=data, headers=headers), timeout=12) as reply:
                return json.load(reply)
        except HTTPError as error:
            raise RuntimeError(f"{path} HTTP {error.code}: {error.read().decode(errors='replace')}") from error

    def status(self):
        return self.request("/api/status?page=arms")

    @contextmanager
    def control(self):
        lease = self.request("/api/control/acquire", {})
        self.token = lease["token"]
        try:
            if lease.get("recovery_only"):
                raise RuntimeError("控制台处于急停恢复会话")
            yield
        finally:
            try:
                self.request("/api/control/release", {})
            finally:
                self.token = None


class RobotFeedback:
    def __init__(self, channel):
        from x2robot import sdk

        self.channel = channel
        self.arms = {"left": sdk.LeftArmControllerStub(channel), "right": sdk.RightArmControllerStub(channel)}
        self.grippers = {"left": sdk.LeftGripperControllerStub(channel),
                         "right": sdk.RightGripperControllerStub(channel)}
        self.base = sdk.ChassisControllerStub(channel)
        self.control = sdk.RobotControlStub(channel)

    def joint_angles(self, side, names):
        state = self.arms[side].get_joint_states(timeout=2)
        positions = dict(zip(state.name, state.position))
        return [positions[name] for name in names]

    def pose(self, side):
        stamped = self.arms[side].get_end_pose(timeout=2)
        if stamped.header.frame_id != f"{side}_arm_neutral":
            raise RuntimeError(f"{side} 臂反馈坐标系为 {stamped.header.frame_id}")
        position, rotation = stamped.pose.position, stamped.pose.orientation
        return [position.x, position.y, position.z], [rotation.x, rotation.y, rotation.z, rotation.w]

    def gripper(self, side):
        return self.grippers[side].get_position(timeout=2).position

    def base_velocity(self):
        velocity = self.base.get_odometry(timeout=2).twist.twist
        return [velocity.linear.x, velocity.linear.y, velocity.angular.z]

    def mode(self):
        return self.control.get_manipulator_control_mode(timeout=2).mode


def read_number(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError("动作数值必须是有限数字")
    return float(value)


def read_vector(values):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("末端增量必须提供三个数值")
    return [read_number(value) for value in values]


def command_target(action, robot, limits):
    kind, side = action["type"], action["side"]
    if kind == "joint":
        joint = action["joint"]
        if type(joint) is not int or not 1 <= joint <= 6:
            raise ValueError("关节编号必须在 1 到 6 之间")
        delta = read_number(action["delta_rad"])
        if abs(delta) > JOINT_STEP:
            raise ValueError("单步关节增量上限为 5 度")
        names = limits["joint_names"]
        before = robot.joint_angles(side, names)
        target = [
            min(upper, max(lower, value))
            for value, lower, upper in zip(before, limits["lower"], limits["upper"], strict=True)
        ]
        if any(abs(value - corrected) > radians(0.75) for value, corrected in zip(before, target)):
            raise ValueError("关节反馈超出控制台标定范围")
        index = joint - 1
        target[index] = min(limits["upper"][index], max(limits["lower"][index], before[index] + delta))
        return "/api/joints", {"side": side, "targets": [target], "speed": JOINT_STEP}, before

    if kind == "pose":
        from scipy.spatial.transform import Rotation

        offset = read_vector(action["delta_xyz_m"])
        angles = read_vector(action.get("delta_rpy_rad", [0, 0, 0]))
        if dist(offset, (0, 0, 0)) > POSE_STEP or dist(angles, (0, 0, 0)) > JOINT_STEP:
            raise ValueError("单步末端增量上限为 2 cm 和 5 度")
        position, quaternion = robot.pose(side)
        target = [value + delta for value, delta in zip(position, offset)]
        rotation = Rotation.from_euler("xyz", angles) * Rotation.from_quat(quaternion)
        return "/api/pose", {"side": side, "xyz": target, "rpy": rotation.as_euler("xyz").tolist(),
                             "speed": POSE_STEP, "angular_speed": 0.15}, position

    target = read_number(action["position_rad"])
    if not limits["gripper_closed_rad"] <= target <= limits["gripper_open_rad"]:
        raise ValueError("夹爪目标超出控制台标定范围")
    return "/api/gripper", {"side": side, "target": target, "speed": 0.15}, robot.gripper(side)


def execute_step(action, console, robot):
    kind, side = action["type"], action["side"]
    if kind not in ("joint", "pose", "gripper") or side not in ("left", "right"):
        raise ValueError("请指定 joint、pose 或 gripper，以及 left 或 right")
    status = console.status()
    if status["estopped"] or status.get("fault") or (status.get("job") or {}).get("state") == "running":
        raise RuntimeError("控制台处于急停、故障或执行中的状态")
    if any(abs(read_number(value)) >= 0.01 for value in robot.base_velocity()):
        raise RuntimeError("底盘尚未停稳")

    limits = status["limits"][side]
    path, payload, before = command_target(action, robot, limits)
    with console.control():
        if kind != "gripper":
            mode = 1 if kind == "joint" else 0
            if robot.mode() != mode:
                console.request("/api/mode", {"kind": "manipulator", "value": mode})
                deadline = monotonic() + 3
                while robot.mode() != mode:
                    if monotonic() >= deadline:
                        raise RuntimeError("控制台未确认机械臂模式")
                    sleep(0.2)
                path, payload, before = command_target(action, robot, limits)
        old_job = (console.status().get("job") or {}).get("id")
        try:
            console.request(path, payload)
            deadline = monotonic() + 15
            while monotonic() < deadline:
                sleep(0.2)
                status = console.status()
                if status["estopped"] or status.get("fault"):
                    raise RuntimeError("执行中触发急停或控制台故障")
                job = status.get("job") or {}
                current_job = job.get("id") and job.get("id") != old_job
                if current_job and job.get("state") in ("failed", "cancelled", "canceled"):
                    raise RuntimeError(f"控制台任务 {job['state']}，{job.get('error')}")
                if kind == "gripper":
                    after = robot.gripper(side)
                    if job.get("state") != "running" and abs(after - payload["target"]) <= 0.025:
                        break
                elif current_job and job.get("state") == "succeeded":
                    after = (robot.joint_angles(side, limits["joint_names"]) if kind == "joint"
                             else robot.pose(side)[0])
                    break
            else:
                raise TimeoutError("未收到动作完成反馈")
        except (Exception, KeyboardInterrupt):
            try:
                console.request("/api/stop", {})
            except Exception as error:
                print(f"停止请求失败：{error}", file=sys.stderr)
            raise
    return {"type": kind, "side": side, "before": before, "command": payload, "after": after}


def save_observation(directory, robot, console, side_video):
    observation = read_arm_observation(robot.channel)
    state = dict(observation.robot_state)
    status = console.status()
    for side, limits in status["limits"].items():
        state[f"{side}_joints_rad"] = robot.joint_angles(side, limits["joint_names"])
    state["manipulator_mode"] = int(robot.mode())
    state["emergency_stop"] = status["estopped"]
    directory.mkdir(parents=True, exist_ok=True)
    cameras = {}
    for name, image in observation.cameras.items():
        cameras[name] = f"{name}.jpg"
        (directory / cameras[name]).write_bytes(image)
    if side_video:
        import cv2

        capture = cv2.VideoCapture(side_video, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 6000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
        ])
        try:
            ok, frame = capture.read()
            if not ok or not cv2.imwrite(str(directory / "side.jpg"), frame):
                raise RuntimeError("侧视视频未返回可保存的画面")
            cameras["side"] = "side.jpg"
        finally:
            capture.release()
    output = directory / "capture.json"
    output.write_text(json.dumps({
        "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "cameras": cameras, "robot_state": state,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", default="192.168.31.124:50051")
    parser.add_argument("--console", default="http://192.168.31.124:8088")
    subparsers = parser.add_subparsers(dest="command", required=True)
    observe = subparsers.add_parser("observe", help="保存相机画面和机器人状态")
    observe.add_argument("directory", type=Path)
    observe.add_argument("--side-video", help="可选 iPhone 视频流地址")
    step = subparsers.add_parser("step", help="执行 JSON 文件中的一个动作并读取反馈")
    step.add_argument("action", type=Path)
    args = parser.parse_args()

    import grpc

    console = Console(args.console)
    try:
        with grpc.insecure_channel(args.sdk) as channel:
            robot = RobotFeedback(channel)
            if args.command == "observe":
                print(save_observation(args.directory, robot, console, args.side_video))
            else:
                action = json.loads(args.action.read_text(encoding="utf-8"))
                print(json.dumps(execute_step(action, console, robot), ensure_ascii=False))
    except (ValueError, KeyError, RuntimeError, OSError, grpc.RpcError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
