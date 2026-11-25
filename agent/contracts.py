"""各模块共享的任务、观测与动作类型。时间戳使用同一单调时钟的秒数。"""

from dataclasses import dataclass
from enum import Enum
from typing import Literal, Mapping


class Stage(Enum):
    PICK = "pick"
    GO_B = "go_b"
    ALIGN = "align"
    POUR = "pour"
    VERIFY_B = "verify_b"
    GO_A = "go_a"
    PLACE = "place"
    DONE = "done"
    ABORTED = "aborted"


Source = Literal["vla", "navigation", "pouring"]


@dataclass(frozen=True)
class Trial:
    number: int
    color: str
    target_ml: int


@dataclass(frozen=True)
class StageContext:
    trial: Trial
    stage: Stage
    execution_id: int  # 每次进入阶段或重试时分配新的编号


@dataclass(frozen=True)
class Observation:
    captured_at: float
    cameras: Mapping[str, object]
    robot_state: Mapping[str, object]


@dataclass(frozen=True)
class Measurements:
    """与当前阶段相关的带时间戳观测，未知或无效的体积用 None 表示。"""

    captured_at: float
    volume_ml: float | None
    features: Mapping[str, object]


@dataclass(frozen=True)
class ActionChunk:
    context: StageContext
    source: Source
    actuator: Literal["arm_gripper", "base"]
    steps: tuple[object, ...]  # 动作表示待选定模型与 SDK 后约定


@dataclass(frozen=True)
class StageEvidence:
    context: StageContext
    observed_at: float
    status: Literal["in_progress", "unknown", "complete", "failed"]
    reason: str
    retryable: bool = False
