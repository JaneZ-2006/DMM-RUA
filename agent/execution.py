"""机器人通信由装配方绑定，仲裁器串行处理动作提交与控制权交接。"""

from dataclasses import dataclass, field
from threading import Lock
from typing import Callable

from .contracts import ActionChunk, Observation, StageContext
from .task import STAGE_PLAN


@dataclass
class QuantumSDKAdapter:
    read_observation: Callable[[], Observation]
    validate_action: Callable[[ActionChunk], None]
    write_action: Callable[[ActionChunk], None]
    stop_motion: Callable[[], None]

    def observe(self) -> Observation:
        return self.read_observation()

    def send(self, action: ActionChunk) -> None:
        # 真机绑定负责整个动作块的维度、单位及限幅检查，再向 SDK 写入。
        self.validate_action(action)
        self.write_action(action)

    def stop(self) -> None:
        # 回调返回时，待发动作已清空且执行端已确认停止。
        self.stop_motion()


@dataclass
class ActionArbiter:
    adapter: QuantumSDKAdapter
    _active: StageContext | None = field(default=None, init=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def handover(self, context: StageContext) -> None:
        with self._lock:
            self._active = None
            self.adapter.stop()
            if context.stage in STAGE_PLAN:
                self._active = context

    def submit(self, action: ActionChunk) -> None:
        with self._lock:
            if self._active != action.context:
                raise ValueError("动作未获当前阶段授权")
            source = STAGE_PLAN[action.context.stage][0]
            actuator = "base" if source == "navigation" else "arm_gripper"
            if action.source != source or action.actuator != actuator or not action.steps:
                raise ValueError("动作来源、执行器或动作块无效")
            self.adapter.send(action)

    def stop(self, reason: str) -> None:
        with self._lock:
            self._active = None
            self.adapter.stop()
