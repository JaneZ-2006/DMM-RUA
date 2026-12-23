"""把项目的阶段执行器接到独立的取瓶流程。"""
from dataclasses import asdict

from pick import HeldBottle, pick_and_home, plan_path
from pick.planner import approach_step_m
from runtime.stage_result import Halt, Status
from tools.geometry import approach_and_lift
from tools.incremental import IncrementalMotion
from tools.manipulation import require_home
from tools.runtime import save


def select_candidate(candidates, color):
    matches = [c for c in candidates if c["color"] == color and c["feasible"] is True]
    if not matches:
        raise Halt("no feasible target grasp", Status.REPLAN_REQUIRED)
    # 安全检查：同一瓶的多个接近方向可沿用后端顺序，原位不同需重新定位。
    if any(c["origin"] != matches[0]["origin"] for c in matches[1:]):
        raise Halt("ambiguous target bottle origin", Status.REPLAN_REQUIRED)
    return matches[0]


class StageArm:
    def __init__(self, ctx, candidate):
        self.ctx = ctx
        self.arm = candidate["arm"]
        self.target = dict(arm=self.arm, color=candidate["color"], candidate_id=candidate["id"])
        self.origin = candidate["origin"]
        self.grasp = candidate["grasp"]
        self.motion = IncrementalMotion(ctx, self.arm, self._act, step_limit=self._step_limit)

    def _step_limit(self, waypoint, start):
        limits = self.motion.limits
        if waypoint in ("pregrasp", "grasp"):
            return approach_step_m(start, self.grasp, limits)
        return limits["max_step_m"]

    def _act(self, action, **params):
        self.ctx.act(action, **self.target, source_sequence=self.ctx.state["sequence"], **params)
        self._require_station()

    def _require_station(self):
        # 安全检查：抓取全程底盘须在 A 点停稳。
        self.ctx.require("base_stopped", "localization_valid")
        if self.ctx.state["base_station"] != "A":
            raise Halt("pick requires station A")

    def plan(self):
        ctx = self.ctx
        self._require_station()
        # 安全检查：使用定位补采后的状态，确认空爪在零位。
        ctx.require("origin_verified")
        if ctx.state["bottle_held"] is not False:
            raise Halt("pick requires an empty gripper")
        require_home(ctx.calibration, ctx.state, self.arm)
        # 安全检查：精靠步长须能从反馈分辨，且不能放宽已有的单步上限。
        limits = self.motion.limits
        fraction, fine = limits["approach_fraction"], limits["fine_step_m"]
        if (fraction is None or not 0 < fraction < 1 or fine is None
                or not limits["position_tolerance_m"] < fine <= limits["max_step_m"]):
            raise Halt("invalid approach step calibration")
        path = plan_path(self.motion.pose(), self.grasp, self.motion.config)
        self.motion.reserve(path, ("pregrasp", "grasp", "lift"), gripper_actions=2)
        return path

    def open_gripper(self, path):
        # 安全检查：先送审参考路径和回程条件，确认开到位才伸臂。
        self._act("open_gripper", path=asdict(path))
        self.ctx.require("gripper_open")

    def _observe(self, waypoint):
        # 安全检查：只追踪已选中的工作臂与瓶子，观测丢失后不沿旧路径继续。
        self.ctx.require("origin_verified")
        for candidate in self.ctx.state["grasp_candidates"]:
            if (candidate["id"] == self.target["candidate_id"] and candidate["arm"] == self.arm
                    and candidate["color"] == self.target["color"] and candidate["feasible"] is True):
                self.grasp = candidate["grasp"]
                if waypoint == "pregrasp":
                    return approach_and_lift(self.grasp, self.motion.config)[0]
                return self.grasp
        raise Halt("lost selected grasp candidate")

    def _require_held(self):
        self.ctx.require("grip_verified", "bottle_held", "slip_free", "upright")

    def move_to(self, waypoint, pose):
        if waypoint == "lift":
            # 从闭爪实测位姿只计算一次提起目标，防止每步叠加提起高度。
            _, lift = approach_and_lift(self.motion.pose(), self.motion.config)
            self.motion.move("lift", pose, self._require_held, observe=lambda: lift)
        else:
            self.motion.move(waypoint, pose, lambda: self.ctx.require("gripper_open"),
                             observe=lambda: self._observe(waypoint))

    def close_gripper(self):
        # 安全检查：对准后才能闭爪，确认接触后才能试提。
        self.ctx.require("grasp_aligned")
        self._act("close_gripper")
        self.ctx.require("gripper_contact")

    def return_home_holding(self, joints_rad):
        self.motion.home(joints_rad, maintain_grip=True, check=self._require_held)
        return HeldBottle(origin=self.origin, **self.target)


def run(ctx):
    # 安全检查：开爪前预留六步预算，避免夹住瓶子后因预算不足而重新规划。
    if ctx.remaining < 6:
        raise Halt("pick requires six actions", Status.REPLAN_REQUIRED)
    candidate = select_candidate(ctx.locate("grasp_candidates"), ctx.task["target_color"])
    device = StageArm(ctx, candidate)
    path = device.plan()
    save(ctx.runtime.directory / "pick_path.json",
         dict(run_id=ctx.task["run_id"], calibration_id=ctx.calibration["calibration_id"],
              source_sequence=ctx.state["sequence"], **device.target, **asdict(path)))
    bottle = pick_and_home(device, path)
    return ctx.complete(**asdict(bottle))
