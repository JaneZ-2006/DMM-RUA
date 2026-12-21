import time
from contextlib import AbstractContextManager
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

    def bind(self, rt):
        super().bind(rt)
        self.data = dict(feedback_valid=True, fault=None, base_stopped=True,
                         base_station="A", localization_valid=True, bottle_held=False,
                         origin_verified=True, volume_mL=0, volume_error_mL=0,
                         next_allowed_actions=["grasp"], evidence=["sim:start"],
                         grasp_candidates=[dict(color=rt.task["target_color"], arm="right",
                                                id="sample", feasible=True, origin=transform(1, 2, 3))])

    def state(self):
        return self.snapshot(dict(self.data, timestamp=time.time()))

    def execute(self, plan, ticket):
        self.rt.validator.consume(plan, ticket)
        action, params = plan["action"], plan["params"]
        if action not in self.data["next_allowed_actions"]:
            raise ValueError(action)
        state = self.data
        if action == "grasp":
            state.update(bottle_held=True, grip_verified=True, transport_ready=True,
                         next_allowed_actions=["navigate_to"])
        elif action == "navigate_to":
            state.update(base_moved=True, within_tolerance=True, base_station=params["station"],
                         alignment_valid=False)
            if params["station"] == "B":
                state.update(rim=[0, 1, 2], cylinder_stable_in_B=True, empty_baseline=True,
                             next_allowed_actions=["align"])
            else:
                state.update(tray_A=transform(1, 0, 0), slot_free=True, next_allowed_actions=["place"])
        elif action == "align":
            state.update(alignment_valid=True, return_path_clear=True, readout_visible=True,
                         reading_valid=True, upright=True, flow_stopped=True, liquid_settled=True,
                         applicable_profiles=["sample"], next_allowed_actions=["pour_increment"])
        elif action == "pour_increment":
            state["volume_mL"] += self.rt.calibration["pour_profiles"][0]["range_mL"][0]
            state.update(next_allowed_actions=["pour_increment", "navigate_to"])
        elif action == "place":
            state.update(bottle_held=False, bottle_stable=True, gripper_clear=True,
                         at_origin=True, next_allowed_actions=[])
        else:
            raise ValueError(action)
        state.update(action_id=plan["action_id"], action_status="COMPLETED",
                     evidence=["sim:" + action])
        return dict(status="COMPLETED", action_id=plan["action_id"])
