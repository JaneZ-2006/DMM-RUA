"""A/B 地图目标导航及底盘反馈。"""

from dataclasses import dataclass, field, replace
from math import dist, hypot, isfinite, pi, remainder
from time import monotonic, sleep
from typing import Callable, Literal, Mapping, cast

from .contracts import ActionChunk, Measurements, Observation, Stage, StageContext, Trial
from .execution import QuantumSDKAdapter
from .runner import TrialRunner


Destination = Literal["A", "B"]
BasePose = tuple[float, float, float]  # 地图坐标 x、y（m）和 yaw（rad）


@dataclass(frozen=True)
class BaseFeedback:
    captured_at: float  # 最近一条新里程计观测的本机单调时间
    map_pose: BasePose | None
    odom_xy: tuple[float, float]
    velocity: tuple[float, float, float]  # vx、vy（m/s）和 wz（rad/s）


@dataclass
class BaseNavigation:
    goals: Mapping[Destination, BasePose]
    read_feedback: Callable[[bool], BaseFeedback]  # 只在导航阶段需要地图位姿
    move_to: Callable[[BasePose], None]
    cancel: Callable[[], None]
    position_tolerance_m: float = 0.05
    yaw_tolerance_rad: float = 0.10
    movement_tolerance_m: float = 0.03
    stop_speed_mps: float = 0.02
    stop_yaw_rate_rad_s: float = 0.03
    stop_hold_s: float = 0.25
    _sent: StageContext | None = field(default=None, init=False)
    _leg: tuple[Trial, Stage] | None = field(default=None, init=False)
    _last_xy: tuple[float, float] | None = field(default=None, init=False)
    _moved: bool = field(default=False, init=False)
    _stopped_since: float | None = field(default=None, init=False)
    _last_sample_at: float | None = field(default=None, init=False)

    def step(
        self, context: StageContext, destination: Destination, observation: Observation
    ) -> ActionChunk | None:
        if context == self._sent:
            return None
        return ActionChunk(context, "navigation", "base", (self.goals[destination],))

    def _base_stopped(self, sample: BaseFeedback, max_age_s: float) -> bool | None:
        vx, vy, wz = sample.velocity
        stamp = sample.captured_at
        if not all(isfinite(value) for value in sample.velocity) or not 0 <= monotonic() - stamp <= max_age_s:
            self._stopped_since = self._last_sample_at = None
            return None
        stopped = hypot(vx, vy) <= self.stop_speed_mps and abs(wz) <= self.stop_yaw_rate_rad_s
        if not stopped:
            self._stopped_since = None
        elif (self._stopped_since is None or self._last_sample_at is None
              or not 0 <= stamp - self._last_sample_at <= max_age_s):
            self._stopped_since = stamp
        self._last_sample_at = stamp
        return self._stopped_since is not None and stamp - self._stopped_since >= self.stop_hold_s

    def _features(self, context: StageContext, sample: BaseFeedback, max_age_s: float) -> dict:
        stopped = self._base_stopped(sample, max_age_s)
        features = {"base_stopped": stopped}
        leg = (context.trial, context.stage)
        if leg != self._leg:
            # 暂停恢复会更换 execution_id，仍属于同一段行程。
            self._leg, self._last_xy, self._moved = leg, None, False
        if context.stage not in (Stage.GO_B, Stage.GO_A):
            return features

        to_b = context.stage == Stage.GO_B
        moved_key = "moved_to_b" if to_b else "returned_to_a"
        at_key = "at_b" if to_b else "at_a"
        pose = sample.map_pose
        if (stopped is None or pose is None
                or not all(isfinite(value) for value in (*pose, *sample.odom_xy))):
            features.update({moved_key: None, at_key: None})
            return features

        if self._last_xy is None or self._sent != context:
            self._last_xy = sample.odom_xy
        advanced = dist(self._last_xy, sample.odom_xy) >= self.movement_tolerance_m
        if advanced:
            self._last_xy = sample.odom_xy
            self._moved = True

        x, y, yaw = pose
        gx, gy, gyaw = self.goals["B" if to_b else "A"]
        features[moved_key] = self._moved
        features[at_key] = (hypot(x - gx, y - gy) <= self.position_tolerance_m
                            and abs(remainder(yaw - gyaw, 2 * pi)) <= self.yaw_tolerance_rad)
        features["base_progress"] = advanced or abs(sample.velocity[2]) > self.stop_yaw_rate_rad_s
        return features

    def attach(self, runner: TrialRunner) -> None:
        """经现有的仲裁器下发底盘动作，并给原有感知补充底盘证据。"""
        arm = runner.arbiter.adapter
        perception = runner.perception
        navigation = self

        class BasePerception:
            def measure(self, context: StageContext, observation: Observation) -> Measurements:
                measurements = perception.measure(context, observation)
                sample = navigation.read_feedback(context.stage in (Stage.GO_B, Stage.GO_A))
                features = navigation._features(context, sample, runner.max_age_s)
                return replace(measurements,
                               captured_at=min(measurements.captured_at, sample.captured_at),
                               features={**measurements.features, **features})

        def validate(action: ActionChunk) -> None:
            if action.actuator == "base":
                dest = "B" if action.context.stage == Stage.GO_B else "A"
                if action.steps != (self.goals[dest],):
                    raise ValueError("底盘目标与当前阶段不符")
            else:
                arm.validate_action(action)

        def write(action: ActionChunk) -> None:
            if action.actuator == "base":
                if self._sent != action.context:
                    self._sent = action.context
                    self.move_to(cast(BasePose, action.steps[0]))
            else:
                arm.write_action(action)

        def stop() -> None:
            try:
                if self._sent is not None:
                    self.cancel()
                    cancelled_at = monotonic()
                    self._stopped_since = self._last_sample_at = None
                    deadline = cancelled_at + runner.max_age_s + self.stop_hold_s
                    while monotonic() <= deadline:
                        sample = self.read_feedback(False)
                        if (sample.captured_at >= cancelled_at
                                and self._base_stopped(sample, runner.max_age_s)):
                            self._sent = None
                            break
                        sleep(0.05)
                    else:
                        raise TimeoutError("取消导航后未确认底盘停稳")
            finally:
                arm.stop()

        runner.navigation = self
        runner.perception = BasePerception()
        runner.arbiter.adapter = QuantumSDKAdapter(arm.observe, validate, write, stop)


def attach_quantum_navigation(
    runner: TrialRunner, robot, goals: Mapping[Destination, BasePose]
) -> BaseNavigation:
    """为已进入 SDK 模式、已启动地图定位的量子一号 Pro 装配 A/B 导航。"""
    from x2robot.sdk import (
        ChassisControlMode, ChassisControlModeParam, ChassisPosition,
        NavigationMode, NavigationModeParam,
    )

    def check(result, operation):
        if not result.is_success:
            raise RuntimeError(f"{operation}失败 ({result.error_code}): {result.error_message}")

    timeout = runner.max_age_s
    check(robot.navigation.set_navigation_mode(
        NavigationModeParam(mode=NavigationMode.BUILT_IN_NAVIGATION), timeout=timeout), "切换内置导航")
    check(robot.chassis.set_control_mode(
        ChassisControlModeParam(mode=ChassisControlMode.GLOBAL), timeout=timeout), "切换全局位姿模式")

    last_stamp = None
    captured_at = float("-inf")

    def read_feedback(include_map_pose: bool) -> BaseFeedback:
        nonlocal last_stamp, captured_at
        requested_at = monotonic()
        odom = robot.chassis.get_odometry(timeout=timeout)
        stamp = (odom.header.stamp.sec, odom.header.stamp.nanosec)
        if last_stamp is None or stamp > last_stamp:
            last_stamp, captured_at = stamp, requested_at
        position = odom.pose.pose.position
        twist = odom.twist.twist
        pose = robot.chassis.get_global_position(timeout=timeout) if include_map_pose else None
        map_pose = (pose.x, pose.y, pose.yaw) if pose is not None else None
        return BaseFeedback(captured_at, map_pose, (position.x, position.y),
                            (twist.linear.x, twist.linear.y, twist.angular.z))

    def move_to(goal: BasePose) -> None:
        x, y, yaw = goal
        result = robot.chassis.move_to_global_position(ChassisPosition(x=x, y=y, yaw=yaw), timeout=timeout)
        check(result, "下发底盘目标")

    def cancel() -> None:
        check(robot.navigation.cancel_navigation(timeout=timeout), "取消导航")

    navigation = BaseNavigation(goals, read_feedback, move_to, cancel)
    navigation.attach(runner)
    return navigation
