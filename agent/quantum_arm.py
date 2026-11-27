"""读取量子一号 Pro 的双臂观测并预览 SDK 末端目标。"""

import argparse
import json
from math import isclose, isfinite
from pathlib import Path
from time import monotonic

from .contracts import ActionChunk, Observation, Stage
from .execution import ActionArbiter, QuantumSDKAdapter
from .task import TRIALS, TaskFSM


GRIPPER_OPEN_RAD = 1.526  # 当前真机控制台的左右夹爪标定


def read_arm_observation(channel, timeout: float = 1.0) -> Observation:
    """保留 SDK 的每臂坐标系和原始夹爪读数，供策略编码使用。"""
    from x2robot import sdk

    captured_at = monotonic()
    cameras = {}
    for view, read in (
        ("front", sdk.HeadCameraStub(channel).get_rgb_image),
        ("left_wrist", sdk.LeftArmCameraStub(channel).get_raw_image),
        ("right_wrist", sdk.RightArmCameraStub(channel).get_raw_image),
    ):
        image = bytes(read(timeout=timeout).data)
        if not image.startswith(b"\xff\xd8"):
            raise ValueError(f"{view} 未返回 JPEG 图像")
        cameras[view] = image

    state = {}
    for side, arm, gripper in (
        ("left", sdk.LeftArmControllerStub(channel), sdk.LeftGripperControllerStub(channel)),
        ("right", sdk.RightArmControllerStub(channel), sdk.RightGripperControllerStub(channel)),
    ):
        stamped = arm.get_end_pose(timeout=timeout)
        position, rotation = stamped.pose.position, stamped.pose.orientation
        state[f"{side}_ee"] = {
            "frame_id": stamped.header.frame_id,
            "position": [position.x, position.y, position.z],
            "orientation_xyzw": [rotation.x, rotation.y, rotation.z, rotation.w],
            "gripper_rad": gripper.get_position(timeout=timeout).position,
        }
    velocity = sdk.ChassisControllerStub(channel).get_odometry(timeout=timeout).twist.twist
    state["base_velocity"] = [velocity.linear.x, velocity.linear.y, velocity.angular.z]
    return Observation(captured_at, cameras, state)


def encode_wallx_observation(observation: Observation) -> dict:
    """按厂商 EX001 客户端的 public_v2 格式编码机械臂观测。"""
    from scipy.spatial.transform import Rotation

    state = {}
    for arm in ("left_ee", "right_ee"):
        feedback = observation.robot_state[arm]
        state[arm] = {
            "position": feedback["position"],
            "rotation_rpy": Rotation.from_quat(feedback["orientation_xyzw"]).as_euler("xyz").tolist(),
            "gripper": feedback["gripper_rad"],
        }
    return {"images": dict(observation.cameras), "state": state}


def preview_wallx_step(response: dict, observation: Observation, index: int = 0) -> dict:
    """按厂商 EX001 客户端的末端动作约定，转换双臂目标。"""
    from scipy.spatial.transform import Rotation

    step = {}
    for arm in ("left_ee", "right_ee"):
        columns = response["actions"][arm]
        step[arm] = {
            "frame_id": observation.robot_state[arm]["frame_id"],
            "position": [float(value) for value in columns["position"][index]],
            "orientation_xyzw": Rotation.from_euler("xyz", columns["rotation_rpy"][index]).as_quat().tolist(),
            "gripper_rad": float(columns["gripper"][index]),
        }
    return step


def prepare_arm_targets(step: dict, observation: Observation) -> dict:
    """将已换算到每臂 SDK 坐标系的目标打包成 SDK 请求。"""
    from x2robot.geometry_msgs import Point, Pose, Quaternion
    from x2robot.sdk import GripperPosition

    if not step:
        raise ValueError("目标帧至少需要一只机械臂")
    requests = {}
    for arm, target in step.items():
        if arm not in ("left_ee", "right_ee"):
            raise ValueError(f"未知机械臂 {arm}")
        frame = observation.robot_state[arm]["frame_id"]
        if target["frame_id"] != frame:
            raise ValueError(f"{arm} 需要 {frame} 坐标系")
        x, y, z = target["position"]
        qx, qy, qz, qw = target["orientation_xyzw"]
        if not all(isfinite(value) for value in (x, y, z)):
            raise ValueError(f"{arm} 末端位置无效")
        if not isclose(qx**2 + qy**2 + qz**2 + qw**2, 1, abs_tol=1e-3):
            raise ValueError(f"{arm} 末端姿态需要单位四元数")
        gripper = target["gripper_rad"]
        if not 0 <= gripper <= GRIPPER_OPEN_RAD:
            raise ValueError(f"{arm} 夹爪目标超出本机控制台配置的 [0, {GRIPPER_OPEN_RAD}] rad")
        requests[arm] = {
            "pose": Pose(position=Point(x=x, y=y, z=z),
                         orientation=Quaternion(x=qx, y=qy, z=qz, w=qw)),
            "gripper": GripperPosition(position=gripper),
        }
    return requests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="SDK 地址")
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--target", type=Path, help="预览一帧已转换到 SDK 坐标系的 JSON 目标")
    targets.add_argument("--wallx-response", type=Path, help="预览 Wall-X JSON 响应的首帧双臂目标")
    args = parser.parse_args()

    import grpc

    with grpc.insecure_channel(args.server) as channel:
        observation = read_arm_observation(channel)
        output = {
            "state": observation.robot_state,
            "camera_bytes": {view: len(data) for view, data in observation.cameras.items()},
            "wallx_state": encode_wallx_observation(observation)["state"],
        }
        target_file = args.target or args.wallx_response
        if target_file:
            step = json.loads(target_file.read_text(encoding="utf-8"))
            if args.wallx_response:
                step = preview_wallx_step(step, observation)
            context = TaskFSM().enter(TRIALS[0], Stage.PICK)
            prepared = {}

            def validate(action):
                frame, = action.steps
                prepared.update(prepare_arm_targets(frame, observation))

            def preview(_action):
                output["preview"] = {
                    arm: {name: message.to_dict(include_default_values=True)
                          for name, message in requests.items()}
                    for arm, requests in prepared.items()
                }

            adapter = QuantumSDKAdapter(lambda: observation, validate, preview, lambda: None)
            arbiter = ActionArbiter(adapter)
            arbiter.handover(context)
            arbiter.submit(ActionChunk(context, "vla", "arm_gripper", (step,)))
        print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
