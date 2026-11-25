"""根据接收端液量预测停流体积。"""

from collections import deque
from dataclasses import dataclass, field
from statistics import linear_regression

from .contracts import ActionChunk, Measurements, Observation, StageContext
from .skills import PouringDecision


@dataclass(frozen=True)
class PourTilt:
    angle_rad: float  # 从直立姿态起算的倾角，0 表示回正


@dataclass
class QuantitativePouringController:
    effective_delay_s: float
    residual_drip_ml: float
    coarse_tilt_rad: float
    fine_tilt_rad: float
    tilt_step_rad: float
    fine_margin_ml: float = 5.0
    tolerance_ml: float = 0.5
    flow_window_s: float = 0.4
    _context: StageContext | None = field(default=None, init=False)
    _samples: deque[tuple[float, float]] = field(default_factory=deque, init=False)
    _tilt_rad: float = field(default=0.0, init=False)
    _fine: bool = field(default=False, init=False)
    _returning: bool = field(default=False, init=False)
    _top_up: bool = field(default=False, init=False)

    def _estimate_flow(self, stamp: float, volume: float) -> float:
        if not self._samples or stamp > self._samples[-1][0]:
            self._samples.append((stamp, volume))
        while len(self._samples) > 1 and self._samples[0][0] < stamp - self.flow_window_s:
            self._samples.popleft()
        if len(self._samples) < 2:
            return 0.0
        first_stamp = self._samples[0][0]
        times, volumes = zip(*self._samples)
        slope, _ = linear_regression([time - first_stamp for time in times], volumes)
        return max(0.0, slope)

    def _action(self, context: StageContext, angle_rad: float) -> ActionChunk:
        self._tilt_rad = angle_rad
        return ActionChunk(context, "pouring", "arm_gripper", (PourTilt(angle_rad),))

    def step(
        self, context: StageContext, observation: Observation, measurements: Measurements
    ) -> PouringDecision:
        volume = measurements.volume_ml
        if volume is None:
            raise ValueError("倒液需要有效的量筒体积")
        if self._context != context:
            self._context = context
            self._samples.clear()
            self._tilt_rad = 0.0
            self._fine = self._returning = self._top_up = False

        remaining = context.trial.target_ml - volume
        if self._returning:
            flags = measurements.features
            if flags.get("bottle_upright") is not True or flags.get("volume_stable") is not True:
                return None
            if remaining <= self.tolerance_ml or self._top_up:
                return "complete"
            self._top_up = True
            self._returning = False
            self._samples.clear()

        flow = self._estimate_flow(measurements.captured_at, volume)
        projected_inflow = flow * self.effective_delay_s + self.residual_drip_ml
        if remaining <= 0 or (self._tilt_rad > 0 and flow > 0 and remaining <= projected_inflow):
            self._returning = True
            return self._action(context, 0.0)

        if self._top_up or remaining <= self.fine_margin_ml + projected_inflow:
            self._fine = True
        desired = self.fine_tilt_rad if self._fine else self.coarse_tilt_rad
        angle = max(self._tilt_rad - self.tilt_step_rad, min(desired, self._tilt_rad + self.tilt_step_rad))
        if angle == self._tilt_rad:
            return None
        return self._action(context, angle)
