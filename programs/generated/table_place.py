"""独立桌面放瓶或紧接 A_PICK 执行，不涉及导航和倒液。"""
from dataclasses import asdict

from place import place_and_home, plan_path
from runtime.stage_result import Halt, Status
from tools.geometry import approach_and_lift, bottle_to_ee
from tools.incremental import IncrementalMotion
from tools.manipulation import require_home
from tools.runtime import save


class StageArm:
    def __init__(self, ctx, target):
        self.ctx = ctx
        # 安全检查：接续取瓶时核对交接信息，独立放瓶时以当前持瓶观测为准。
        picked = ctx.previous.get("A_PICK")
        bottle = picked["artifacts"] if picked else ctx.state.get("held_bottle")
        if not bottle or bottle["color"] != ctx.task["target_color"]:
            raise Halt("missing or incorrect held bottle")
        self.arm = bottle["arm"]
        self.bottle = dict(arm=self.arm, color=bottle["color"], candidate_id=bottle["candidate_id"])
        self.target = target
        self.motion = IncrementalMotion(ctx, self.arm, self._act)

    def _require_held(self):
        self.ctx.require("bottle_held", "grip_verified", "slip_free", "upright")
        held = self.ctx.state["held_bottle"]
        if any(held[key] != value for key, value in self.bottle.items()):
            raise Halt("held bottle or arm mismatch")

    def _act(self, action, **params):
        self.ctx.act(action, **self.bottle, target_id=self.target["id"],
                     source_sequence=self.ctx.state["sequence"], **params)
        self.ctx.require("base_stopped", "localization_valid")

    def plan(self):
        ctx = self.ctx
        # 安全检查：持瓶零位、目标空闲、底盘停稳后才允许伸臂。
        ctx.require("base_stopped", "localization_valid", "slot_free")
        self._require_held()
        require_home(ctx.calibration, ctx.state, self.arm)
        path = plan_path(self.motion.pose(), self.target["T_arm_bottle"], ctx.state["T_ee_bottle"],
                         self.motion.config)
        self.motion.reserve(path, ("above", "lower", "retreat"), gripper_actions=1)
        return path

    def _observe(self, above=False):
        target = self.ctx.state.get("table_target")
        # 安全检查：在同一空位上更新落点，不能换成另一个目标。
        if not target or target["id"] != self.target["id"]:
            raise Halt("table target changed")
        self.target = target
        lower = bottle_to_ee(target["T_arm_bottle"], self.ctx.state["T_ee_bottle"])
        return approach_and_lift(lower, self.motion.config)[1] if above else lower

    def move_above(self, path):
        def check():
            self._require_held()
            self.ctx.require("slot_free")

        self.motion.move("above", path.above, check, observe=lambda: self._observe(above=True),
                         path=asdict(path))

    def lower(self, pose):
        def check():
            self._require_held()
            if not self.ctx.state.get("bottle_supported"):
                self.ctx.require("slot_free")

        self.motion.move("lower", pose, check, observe=self._observe)
        # 安全检查：到达目标高度不代表桌面已支撑瓶底。
        self.ctx.require("at_target", "bottle_supported")

    def _require_released(self):
        # 安全检查：确认瓶子放稳且不再随爪，才可退离和回程。
        self.ctx.require("gripper_open", "at_target", "upright", "bottle_stable")
        if self.ctx.state["bottle_held"] is not False:
            raise Halt("release unconfirmed")

    def release(self):
        self._act("open_gripper")
        self._require_released()

    def retreat(self, pose):
        retreat, _ = approach_and_lift(self.motion.pose(), self.motion.config)
        self.motion.move("retreat", pose, self._require_released, observe=lambda: retreat)
        # 安全检查：夹爪离开瓶身后才允许空爪归零。
        self.ctx.require("gripper_clear")

    def return_home_empty(self, joints_rad):
        def check():
            self._require_released()
            self.ctx.require("gripper_clear")

        self.motion.home(joints_rad, maintain_grip=False, check=check)


def run(ctx):
    # 安全检查：在持瓶零位预留五步预算，防止松爪后中途重新规划。
    if ctx.remaining < 5:
        raise Halt("table placement requires five actions", Status.REPLAN_REQUIRED)
    target = ctx.locate("table_target")
    device = StageArm(ctx, target)
    path = device.plan()
    save(ctx.runtime.directory / "place_path.json",
         dict(run_id=ctx.task["run_id"], calibration_id=ctx.calibration["calibration_id"],
              source_sequence=ctx.state["sequence"], target=target, **device.bottle, **asdict(path)))
    place_and_home(device, path)
    return ctx.complete(**device.bottle, target=device.target)
