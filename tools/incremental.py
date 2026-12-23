"""滚动规划。每次只向校验器提交一个可执行子目标，下一步从新反馈重新计算。"""
from math import isfinite

from runtime.stage_result import Halt, Status
from tools.geometry import pose_error, pose_step
from tools.manipulation import get_ee_pose, require_home


class IncrementalMotion:
    def __init__(self, ctx, arm, act, *, step_limit=None):
        self.ctx, self.arm, self.act = ctx, arm, act
        self.step_limit = step_limit
        self.limits = ctx.calibration["incremental"]
        self.config = ctx.calibration["arms"][arm]
        self._sequence = None
        # 安全检查：真机不使用模拟步长，未标定时不开始动作。
        for key in ("max_step_m", "max_rotation_rad", "max_joint_step_rad",
                    "position_tolerance_m", "rotation_tolerance_rad",
                    "max_target_shift_m", "max_target_rotation_rad"):
            value = self.limits[key]
            if value is None or not isfinite(value) or value <= 0:
                raise Halt("invalid incremental calibration: " + key)

    def pose(self):
        # 同一反馈帧只读一次。每次 act 刷新状态后重新取得实测起点。
        sequence = self.ctx.state["sequence"]
        if self._sequence != sequence:
            self._pose = get_ee_pose(self.ctx.runtime, self.arm)
            self._sequence = sequence
        return self._pose

    def _next(self, name, start, goal):
        limit = self.limits["max_step_m"]
        if self.step_limit:
            limit = min(limit, self.step_limit(name, start))
        command, final = pose_step(start, goal, limit, self.limits["max_rotation_rad"])
        return command, final, limit

    def reserve(self, path, waypoints, gripper_actions):
        """按执行时的步长规则估算预算，不缓存指令，关节回程至少需要一步。"""
        required = gripper_actions + 1
        start = path.start
        for name in waypoints:
            goal = getattr(path, name)
            while True:
                required += 1
                if required > self.ctx.remaining:
                    raise Halt("insufficient budget for nominal path", Status.REPLAN_REQUIRED)
                start, final, _ = self._next(name, start, goal)
                if final:
                    break

    def _reached(self, actual, goal):
        distance, angle = pose_error(actual, goal)
        return (distance <= self.limits["position_tolerance_m"]
                and angle <= self.limits["rotation_tolerance_rad"])

    def move(self, name, reference, check, *, observe, **first):
        """observe 追踪同一对象。试提和退离使用接触时确定的固定目标。"""
        def goal_from_frame():
            goal = observe()
            # 安全检查：限制相对初始目标的累计漂移，不能一直追逐移动目标。
            distance, angle = pose_error(reference, goal)
            if (distance > self.limits["max_target_shift_m"]
                    or angle > self.limits["max_target_rotation_rad"]):
                raise Halt(f"{name} target moved outside tracking range")
            return goal

        goal = goal_from_frame()
        while True:
            start = self.pose()
            command, final, limit = self._next(name, start, goal)
            self.act("move_ee_absolute", waypoint=name, start_pose=start, goal=goal,
                     pose=command, step_limit_m=limit, final_step=final, **first)
            first = {}
            self.ctx.require("ee_reached")
            check()
            actual = self.pose()
            # 安全检查：控制器完成信号必须与实测子目标一致。
            if not self._reached(actual, command):
                raise Halt(f"{name} step missed its commanded pose")
            goal = goal_from_frame()
            if final and self._reached(actual, goal):
                return
            if name == "lower" and self.ctx.state.get("bottle_supported"):
                raise Halt("unexpected support before placement target")
            if not final and self._reached(start, actual) and not self._reached(actual, goal):
                raise Halt(f"{name} made no measurable progress")

    def home(self, joints, maintain_grip, check):
        """从实测关节重新计算下一段，带载与空载都交给控制器校验。"""
        step = self.limits["max_joint_step_rad"]
        tolerance = self.config["home_tolerance_rad"]
        while True:
            start = self.ctx.state["arm_joints_rad"][self.arm]
            # 安全检查：不能从缺失关节或上次指令推测带载回程起点。
            if not start or len(start) != len(joints):
                raise Halt("missing home step feedback")
            delta = [target - actual for target, actual in zip(joints, start)]
            error = max(map(abs, delta))
            final = error <= step + 1e-12
            command = joints if final else [a + d * step / error for a, d in zip(start, delta)]
            self.act("return_home", start_joints_rad=start, joints_rad=command,
                     home_joints_rad=joints, final_step=final, maintain_grip=maintain_grip)
            check()
            if final:
                require_home(self.ctx.calibration, self.ctx.state, self.arm)
                return
            actual = self.ctx.state["arm_joints_rad"][self.arm]
            if (not actual or len(actual) != len(joints)
                    or any(abs(a - b) > tolerance for a, b in zip(actual, command))
                    or max(abs(a - b) for a, b in zip(actual, joints)) >= error):
                raise Halt("home step missed its target or made no progress")
