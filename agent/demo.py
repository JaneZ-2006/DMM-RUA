"""离线联调用的脚本反馈，每收到一个动作才更新对应阶段的模拟观测。"""

from time import monotonic

from .contracts import ActionChunk, Measurements, Observation, Stage, StageContext, Trial
from .execution import ActionArbiter, QuantumSDKAdapter
from .navigation import BaseFeedback, BaseNavigation, BasePose, Destination
from .pouring import PourTilt, QuantitativePouringController
from .runner import TrialRunner
from .skills import CompletionChecker, REQUIRED, WallXPolicy
from .task import TaskFSM


DEMO_GOALS: dict[Destination, BasePose] = {"A": (0.0, 0.0, 0.0), "B": (1.0, 0.0, 1.57)}
DEMO_FINE_TILT_RAD = 0.3
DEMO_DRIP_ML = 0.5


class DemoScene:
    def __init__(self) -> None:
        self.flags: dict[str, bool] = {}
        self.volume_ml = 0.0
        self._tilt_rad = self._pending_drip_ml = 0.0
        self.base_pose: BasePose = DEMO_GOALS["A"]
        self.base_goal: BasePose | None = None

    def reset(self, trial: Trial) -> bool:
        self.flags = dict.fromkeys((key for keys in REQUIRED.values() for key in keys), False)
        self.flags.update(base_stopped=True, cylinder_stable_b=True, bottle_upright=True)
        self.volume_ml = 0.0
        self.stop_pour()
        self.base_pose = DEMO_GOALS["A"]
        self.base_goal = None
        return True

    def observe(self) -> Observation:
        if self._tilt_rad > 0:
            self.volume_ml += 0.5 if self._tilt_rad <= DEMO_FINE_TILT_RAD else 3.5
        elif self._pending_drip_ml:
            self.volume_ml += self._pending_drip_ml
            self._pending_drip_ml = 0.0
        elif self.flags.get("bottle_upright"):
            self.flags["volume_stable"] = True
        return Observation(monotonic(), {}, {**self.flags, "volume_ml": self.volume_ml})

    def measure(self, context: StageContext, observation: Observation) -> Measurements:
        return Measurements(observation.captured_at, observation.robot_state["volume_ml"],
                            observation.robot_state)

    def apply(self, action: ActionChunk) -> None:
        stage = action.context.stage
        if stage == Stage.POUR:
            tilt, = action.steps
            if tilt.angle_rad == 0.0 and self._tilt_rad > 0:
                self._pending_drip_ml = DEMO_DRIP_ML
            self._tilt_rad = tilt.angle_rad
            self.flags.update(bottle_upright=tilt.angle_rad == 0.0, volume_stable=False)
            return
        self.flags.update(dict.fromkeys(REQUIRED[stage], True))

    def stop_pour(self) -> None:
        self._tilt_rad = self._pending_drip_ml = 0.0

    def move_base(self, goal: BasePose) -> None:
        self.base_goal = goal

    def stop_base(self) -> None:
        self.base_goal = None

    def base_feedback(self, include_map_pose: bool) -> BaseFeedback:
        velocity = (0.0, 0.0, 0.0)
        if self.base_goal is not None and self.base_pose != self.base_goal:
            self.base_pose = self.base_goal
            velocity = (0.0, 0.0, 0.2)  # 到达位置后仍在收尾，下一帧才停稳
        pose = self.base_pose if include_map_pose else None
        return BaseFeedback(monotonic(), pose, self.base_pose[:2], velocity)


def validate_demo_action(action: ActionChunk) -> None:
    if action.source == "pouring" and len(action.steps) == 1 and isinstance(action.steps[0], PourTilt):
        return
    if not all(isinstance(step, str) and step.startswith("离线") for step in action.steps):
        raise ValueError("演示端仅接受离线动作标记")


def build_runner() -> TrialRunner:
    scene = DemoScene()
    adapter = QuantumSDKAdapter(scene.observe, validate_demo_action, scene.apply, scene.stop_pour)
    policy = WallXPolicy(
        predict_batch=lambda batch: [[f"离线执行 {item['instruction']}"] for item in batch],
        encode_observation=lambda obs: dict(obs.robot_state),
    )
    navigation = BaseNavigation(DEMO_GOALS, scene.base_feedback, scene.move_base, scene.stop_base,
                                stop_hold_s=0)
    pouring = QuantitativePouringController(effective_delay_s=0.0, residual_drip_ml=DEMO_DRIP_ML,
                                            coarse_tilt_rad=0.6, fine_tilt_rad=DEMO_FINE_TILT_RAD,
                                            tilt_step_rad=0.3)
    runner = TrialRunner(TaskFSM(), policy, navigation, pouring, scene,
                         CompletionChecker(), ActionArbiter(adapter), reset_ready=scene.reset, poll_s=0)
    navigation.attach(runner)
    return runner
