"""选择 VLA 推理服务，并用保存的观测预览双臂动作。"""

import argparse
import base64
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Callable

from .contracts import ActionChunk, Observation, StageContext
from .quantum_arm import encode_wallx_observation, preview_wallx_step


WALLX_ENDPOINT = "wss://maas-api.x2robot.com/v1/vla/wallx"
CAMERAS = ("front", "left_wrist", "right_wrist")
ARMS = ("left_ee", "right_ee")
EX001_STATE_WIDTHS = {
    "follow1_joints_cur": 7,
    "follow2_joints_cur": 7,
    "velocity_decomposed_odom": 3,
    "lift": 1,
    "head_pos": 2,
    "odom_yaw_angle": 1,
    "odom_pos_relative": 2,
}


def _ex001_request(observation: Observation, data: dict, instruction: str) -> dict:
    import numpy as np

    state = {}
    for index, arm in enumerate(ARMS, start=1):
        pose = data["state"][arm]
        state[f"follow{index}_pos"] = np.asarray(
            [*pose["position"], *pose["rotation_rpy"], pose["gripper"]], dtype=np.float32,
        )
    for name, width in EX001_STATE_WIDTHS.items():
        values = np.asarray(observation.robot_state[name], dtype=np.float32)
        if values.shape != (width,) or not np.isfinite(values).all():
            raise ValueError(f"EX001 的 {name} 必须包含 {width} 个有限数值")
        state[name] = values
    views = {
        dest: base64.b64encode(data["images"][source]).decode("ascii")
        for source, dest in zip(CAMERAS, ("camera_front", "camera_left", "camera_right"))
    }
    return {"views": views, "state": state, "instruction": instruction}


def _arm_columns(response: dict, backend: str) -> dict:
    import numpy as np

    result = {}
    for index, arm in enumerate(ARMS, start=1):
        if backend == "wallx":
            raw = response["actions"][arm]
            position, rotation, gripper = (
                np.asarray(raw[key], dtype=float) for key in ("position", "rotation_rpy", "gripper")
            )
            if (position.ndim != 2 or position.shape[1] != 3 or rotation.shape != position.shape
                    or gripper.shape not in ((len(position),), (len(position), 1))):
                raise ValueError(f"Wall-X 的 {arm} 需要 N × 3 位置、N × 3 姿态和 N 个夹爪目标")
            rows = np.column_stack((position, rotation, gripper))
        else:
            rows = np.asarray(response[f"follow{index}_pos"], dtype=float)
        if rows.ndim != 2 or rows.shape[1] != 7 or not len(rows) or not np.isfinite(rows).all():
            raise ValueError(f"{backend} 的 {arm} 必须返回有限的 N × 7 动作")
        result[arm] = {"position": rows[:, :3], "rotation_rpy": rows[:, 3:6], "gripper": rows[:, 6]}
    return result


@dataclass
class RemoteVLAPolicy:
    backend: str
    request: Callable[[dict], dict]
    metadata: dict
    embodiment: str = "quanta_x1_pro/gripper-g"

    def infer(self, instruction: str, observation: Observation) -> list[dict]:
        data = encode_wallx_observation(observation)
        data["images"] = {name: data["images"][name] for name in CAMERAS}
        if self.backend == "wallx":
            payload = {
                "embodiment": self.embodiment,
                "normalization": "provided",
                "instruction": instruction,
                "observation": data,
                "return_body": {"car_pose": False, "head_pose": False, "lift": False},
            }
        else:
            payload = _ex001_request(observation, data, instruction)
        response = self.request(payload)
        if "error" in response:
            raise RuntimeError(f"{self.backend} 推理失败：{response['error']}")
        actions = _arm_columns(response, self.backend)
        lengths = {len(arm["position"]) for arm in actions.values()}
        if len(lengths) != 1:
            raise ValueError(f"{self.backend} 返回的左右臂动作长度不同")
        count = lengths.pop()
        return [preview_wallx_step({"actions": actions}, observation, index) for index in range(count)]

    def predict(self, context: StageContext, instruction: str, observation: Observation) -> ActionChunk:
        first = self.infer(instruction, observation)[0]
        return ActionChunk(context, "vla", "arm_gripper", (first,))


@contextmanager
def connect_vla(backend: str, endpoint: str | None = None, *, api_key: str | None = None,
                embodiment: str = "quanta_x1_pro/gripper-g", timeout: float = 30.0):
    """复用一条 WebSocket 会话提供 TrialRunner 所需的策略接口。"""
    if backend not in ("wallx", "openpi-ex001"):
        raise ValueError(f"未知 VLA 后端 {backend}")
    if backend == "wallx":
        endpoint = endpoint or WALLX_ENDPOINT
        api_key = api_key or os.getenv("WALLX_API_KEY")
        if not api_key:
            raise ValueError("Wall-X 需要 WALLX_API_KEY")
    elif not endpoint:
        raise ValueError("openpi-ex001 需要指定推理服务地址")

    import msgpack
    import msgpack_numpy
    import numpy as np
    from websockets.sync.client import connect

    def unpack_array(value):
        if value.get(b"nd") or b"__ndarray__" in value:
            dtype = np.dtype(value[b"type"] if b"nd" in value else value[b"dtype"])
            if dtype.kind not in "buif":
                raise ValueError(f"VLA 返回不支持的数组类型 {dtype}")
            return np.frombuffer(value[b"data"], dtype=dtype).reshape(value[b"shape"])
        return value

    def unpack(message):
        if isinstance(message, str):
            raise RuntimeError(f"{backend} 服务错误：{message}")
        return msgpack.unpackb(message, raw=False, strict_map_key=False, object_hook=unpack_array)

    headers = {"Authorization": f"Bearer {api_key}"} if backend == "wallx" else None
    with connect(endpoint, additional_headers=headers, compression=None, max_size=None,
                 open_timeout=timeout) as socket:
        metadata = unpack(socket.recv(timeout=timeout))

        def request(payload):
            socket.send(msgpack.packb(payload, default=msgpack_numpy.encode, use_bin_type=True))
            return unpack(socket.recv(timeout=timeout))

        yield RemoteVLAPolicy(backend, request, metadata, embodiment)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True, choices=("wallx", "openpi-ex001"))
    parser.add_argument("--endpoint", help="推理服务 WebSocket 地址")
    parser.add_argument("--observation", required=True, type=Path, help="观测 JSON 文件")
    parser.add_argument("--instruction", required=True, help="操作指令")
    parser.add_argument("--embodiment", default="quanta_x1_pro/gripper-g", help="Wall-X 本体名")
    args = parser.parse_args()

    snapshot = json.loads(args.observation.read_text(encoding="utf-8"))
    cameras = {
        name: (args.observation.parent / snapshot["cameras"][name]).read_bytes() for name in CAMERAS
    }
    observation = Observation(monotonic(), cameras, snapshot["robot_state"])
    with connect_vla(args.backend, args.endpoint, embodiment=args.embodiment) as policy:
        actions = policy.infer(args.instruction, observation)
        print(json.dumps({
            "backend": args.backend,
            "server_prompt": policy.metadata.get("prompt"),
            "actions": actions,
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
