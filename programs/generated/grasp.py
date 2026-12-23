"""把项目的阶段执行器接到独立的取瓶流程。"""
from dataclasses import asdict

from pick import HeldBottle, pick_and_home, plan_path
from runtime.stage_result import Halt, Status
from tools.manipulation import get_ee_pose, require_home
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

    def _act(self, action, **params):
        self.ctx.act(action, **self.target, **params)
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
        start = get_ee_pose(ctx.runtime, self.arm)
        return plan_path(start, self.grasp, ctx.calibration["arms"][self.arm])

    def open_gripper(self, path):
        # 安全检查：开爪前将整条路径交给校验器，确认开到位才伸臂。
        self._act("open_gripper", path=asdict(path), source_sequence=self.ctx.state["sequence"])
        self.ctx.require("gripper_open")

    def move_to(self, waypoint, pose):
        self._act("move_ee_absolute", waypoint=waypoint, pose=pose)
        # 安全检查：试提后确认瓶随爪运动且无滑动，才允许持瓶回程。
        if waypoint == "lift":
            self.ctx.require("ee_reached", "grip_verified", "bottle_held", "slip_free", "upright")
        else:
            self.ctx.require("ee_reached", "gripper_open")

    def close_gripper(self):
        # 安全检查：对准后才能闭爪，确认接触后才能试提。
        self.ctx.require("grasp_aligned")
        self._act("close_gripper")
        self.ctx.require("gripper_contact")

    def return_home_holding(self, joints_rad):
        self._act("return_home", joints_rad=joints_rad, maintain_grip=True)
        # 安全检查：核对回程后的实测关节和持瓶反馈。
        require_home(self.ctx.calibration, self.ctx.state, self.arm)
        self.ctx.require("bottle_held", "grip_verified", "slip_free", "upright")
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
