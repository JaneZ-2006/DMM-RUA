import time
from contextlib import AbstractContextManager
from copy import deepcopy
from uuid import uuid4


class OfflineValidator:
    """Single-use tickets for offline fixtures only."""

    def __init__(self):
        self.plans = {}

    def validate(self, plan):
        ticket = uuid4().hex
        self.plans[ticket] = plan
        return ticket

    def consume(self, plan, ticket):
        if self.plans.pop(ticket) != plan:
            raise ValueError("unexpected action")


class OfflineBackend(AbstractContextManager):
    def bind(self, rt):
        self.rt = rt
        self.sequence = 0

    def __exit__(self, *args):
        pass

    def snapshot(self, data):
        self.sequence += 1
        return dict(data, sequence=self.sequence, run_id=self.rt.task["run_id"],
                    trial=self.rt.task["trial"], phase=self.rt.task["current_stage"],
                    calibration_id=self.rt.calibration["calibration_id"])


def transform(x, y, z):
    return [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]


class Simulation(OfflineBackend):
    """Deterministic contract fixture, no physics."""

    mode = "simulation"

    def __init__(self, arm="right"):
        self.arm = arm

    def bind(self, rt):
        super().bind(rt)
        self.ee_pose = transform(0, 0, 0)
        joints = {arm: deepcopy(config["home_joints_rad"]) for arm, config in rt.calibration["arms"].items()}
        self.data = dict(feedback_valid=True, fault=None, base_stopped=True,
                         base_station="A", localization_valid=True, bottle_held=False,
                         origin_verified=True,
                         arm_joints_rad=joints, next_allowed_actions=["open_gripper"],
                         evidence=["sim:start"],
                         grasp_candidates=[dict(color=rt.task["target_color"], arm=self.arm,
                                                id="sample", feasible=True, origin=transform(1, 2, 3),
                                                grasp=transform(0.3, 0, 0))])
        if "TABLE_PLACE" in rt.stages:
            self.data.update(table_target=dict(id="desk", T_arm_bottle=transform(0.35, 0.1, -0.05)),
                             slot_free=True, T_ee_bottle=transform(0.05, 0, -0.05))
        if rt.task["current_stage"] == "TABLE_PLACE":
            self.data.update(held_bottle=dict(arm=self.arm, color=rt.task["target_color"],
                                              candidate_id="sample"),
                             bottle_held=True, grip_verified=True, slip_free=True, upright=True,
                             gripper_open=False, next_allowed_actions=["move_ee_absolute"])

    def get_ee_pose(self, arm):
        return self.ee_pose

    def state(self):
        # 新一帧的瓶子或目标变化不能改写上一阶段的交接证据。
        return self.snapshot(dict(deepcopy(self.data), timestamp=time.time()))

    def execute(self, plan, ticket):
        self.rt.validator.consume(plan, ticket)
        action, params = plan["action"], plan["params"]
        if action not in self.data["next_allowed_actions"]:
            raise ValueError(action)
        state = self.data
        if action == "open_gripper":
            state.update(gripper_open=True, next_allowed_actions=["move_ee_absolute"])
            if plan["phase"] == "TABLE_PLACE":
                state.update(bottle_held=False, held_bottle=None, grip_verified=False,
                             gripper_contact=False, bottle_stable=True)
        elif action == "move_ee_absolute":
            self.ee_pose = params["pose"]
            # 只为回程反馈构造两维模拟关节，不代表真机逆解。
            home = self.rt.calibration["arms"][params["arm"]]["home_joints_rad"]
            state["arm_joints_rad"][params["arm"]] = [a + self.ee_pose[i][3] for i, a in enumerate(home)]
            final = params["final_step"]
            state["ee_reached"] = True
            if params["waypoint"] == "grasp":
                state["grasp_aligned"] = final
                if final:
                    state["next_allowed_actions"] = ["move_ee_absolute", "close_gripper"]
            elif params["waypoint"] == "lift":
                state.update(bottle_held=True, grip_verified=True, slip_free=True, upright=True,
                             held_bottle={key: params[key] for key in ("arm", "color", "candidate_id")},
                             next_allowed_actions=["return_home" if final else "move_ee_absolute"])
            elif params["waypoint"] == "lower" and final:
                state.update(bottle_supported=True, at_target=True, slot_free=False,
                             next_allowed_actions=["open_gripper"])
            elif params["waypoint"] == "retreat" and final:
                state.update(gripper_clear=True, next_allowed_actions=["return_home"])
        elif action == "close_gripper":
            state.update(gripper_open=False, gripper_contact=True,
                         next_allowed_actions=["move_ee_absolute"])
        elif action == "return_home":
            state["arm_joints_rad"][params["arm"]] = params["joints_rad"][:]
            if params["final_step"]:
                self.ee_pose = transform(0, 0, 0)
                placing_next = plan["phase"] == "A_PICK" and "TABLE_PLACE" in self.rt.stages
                state.update(transport_ready=state["bottle_held"],
                             next_allowed_actions=["move_ee_absolute"] if placing_next else [])
        else:
            raise ValueError(action)
        state.update(action_id=plan["action_id"], action_status="COMPLETED",
                     evidence=["sim:" + action])
        return dict(status="COMPLETED", action_id=plan["action_id"])
