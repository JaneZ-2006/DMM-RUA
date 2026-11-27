"""技能接入点。策略输出交给仲裁器，感知结果供技能和完成条件检查共用。"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol

from .contracts import ActionChunk, Measurements, Observation, Stage, StageContext, StageEvidence


class VLAPolicy(Protocol):
    def predict(
        self, context: StageContext, instruction: str, observation: Observation
    ) -> ActionChunk: ...


@dataclass
class WallXPolicy:
    """连接已加载的 wall-x adapter.predict_batch，按检查点接口编码观测。"""

    predict_batch: Callable[[list[dict]], Iterable[Iterable[object]]]
    encode_observation: Callable[[Observation], dict]

    def predict(
        self, context: StageContext, instruction: str, observation: Observation
    ) -> ActionChunk:
        payload = {"observation": self.encode_observation(observation), "instruction": instruction}
        trajectory, = self.predict_batch([payload])
        # 每次只提交首步，下一次推理读取最新观测。
        steps = iter(trajectory)
        try:
            first = next(steps)
        except StopIteration as exc:
            raise ValueError("wall-x 返回空动作块") from exc
        return ActionChunk(context, "vla", "arm_gripper", (first,))


class Navigation(Protocol):
    def step(
        self, context: StageContext, destination: Literal["A", "B"], observation: Observation
    ) -> ActionChunk | None: ...  # 目标已下发时等待新反馈


PouringDecision = ActionChunk | Literal["complete"] | None


class PouringController(Protocol):
    def step(
        self, context: StageContext, observation: Observation, measurements: Measurements
    ) -> PouringDecision:
        """返回倾倒动作、完成信号或 None（等待观测）。"""
        ...


class Perception(Protocol):
    def measure(self, context: StageContext, observation: Observation) -> Measurements: ...


# 每个布尔字段均由观测模块根据当前画面、轨迹或 SDK 反馈生成。
REQUIRED = {
    Stage.PICK: ("target_color", "lifted", "held", "transport_pose"),
    Stage.GO_B: ("moved_to_b", "at_b", "base_stopped", "held"),
    Stage.ALIGN: ("aligned", "cylinder_stable_b", "base_stopped"),
    Stage.POUR: ("pour_finished", "bottle_upright", "volume_stable"),
    Stage.VERIFY_B: ("retracted", "held", "transport_pose", "cylinder_stable_b", "volume_stable"),
    Stage.GO_A: ("returned_to_a", "at_a", "base_stopped", "held"),
    Stage.PLACE: ("released", "retracted", "at_original_slot", "bottle_upright"),
}


class CompletionChecker:
    def assess(
        self, context: StageContext, observation: Observation, measurements: Measurements
    ) -> StageEvidence:
        flags = measurements.features
        stage = context.stage
        stamp = min(observation.captured_at, measurements.captured_at)

        def evidence(status, reason):
            return StageEvidence(context, stamp, status, reason)

        if flags.get("failure"):
            return StageEvidence(context, stamp, "failed", str(flags["failure"]),
                                 stage == Stage.PICK and flags.get("retryable") is True)
        if stage in (Stage.ALIGN, Stage.POUR, Stage.VERIFY_B):
            volume = measurements.volume_ml
            if volume is None or not isfinite(volume) or volume < 0:
                status = "failed" if stage == Stage.POUR else "unknown"
                return evidence(status, "量筒读数无效")
        navigation = stage in (Stage.GO_A, Stage.GO_B)
        guards = ("held", "transport_pose") if navigation else ("base_stopped",)
        if stage == Stage.POUR:
            guards += ("cylinder_stable_b",)
            if "pour_finished" not in flags:
                flags = {**flags, "pour_finished": False}
        if any(flags.get(key) is not True for key in guards):
            return evidence("unknown", "等待动作前提确认")
        required = REQUIRED[stage]
        if any(type(flags.get(key)) is not bool for key in required):
            return evidence("unknown", "阶段证据缺失")
        pending = [key for key in required if not flags[key]]
        if pending:
            return evidence("in_progress", ", ".join(pending))
        return evidence("complete", "当前阶段条件全部满足")
