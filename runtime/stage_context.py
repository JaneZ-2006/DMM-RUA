from runtime.stage_result import Halt, StageResult, Status
from tools.motion_validator import motion

POUR_FEEDBACK = ("base_stopped", "bottle_held", "upright", "flow_stopped",
                 "liquid_settled", "cylinder_stable_in_B", "reading_valid")


class StageContext:
    def __init__(self, runtime, state, experience, budget):
        self.runtime = runtime
        self.task = runtime.task
        self.previous = self.task["evidence"]
        self.calibration = runtime.calibration
        self.experience = experience
        self.remaining = budget
        self.executed = False
        self.state = state
        self.check()

    def check(self):
        if self.state.get("fault") or self.state.get("action_status") == "UNKNOWN":
            raise Halt("fault or unknown action outcome")
        if self.state.get("feedback_valid") is not True:
            raise Halt("unreliable feedback")

    def refresh(self):
        self.state = self.runtime.refresh_state()
        self.check()

    def require(self, *flags):
        missing = [name for name in flags if self.state.get(name) is not True]
        if missing:
            raise Halt("missing confirmation: " + ", ".join(missing))

    def locate(self, key):
        # One additional synchronized sample for missing perception.
        if not self.state.get(key):
            self.refresh()
        if not self.state.get(key):
            raise Halt("missing observation: " + key, Status.REPLAN_REQUIRED)
        return self.state[key]

    def act(self, action, **params):
        if self.remaining <= 0:
            raise Halt("stage action budget exhausted", Status.REPLAN_REQUIRED)
        self.runtime.supervisor.check()
        if action not in self.state["next_allowed_actions"]:
            raise Halt("action unavailable: " + action)
        self.remaining -= 1
        result = motion(self.runtime, action, **params)
        self.refresh()
        if self.state["action_id"] != result["action_id"]:
            raise Halt("feedback action mismatch")
        if self.state["action_status"] != "COMPLETED":
            raise Halt("unconfirmed execution")
        self.executed = True

    def complete(self, **artifacts):
        return StageResult(Status.SUCCESS, artifacts=artifacts)

    def verify(self, result):
        stage = self.task["current_stage"]
        self.check()
        if not self.state.get("evidence"):
            raise Halt("missing final evidence")
        if stage != "POUR" and not self.executed:
            raise Halt("no new execution feedback")
        if stage == "POUR":
            self.require(*POUR_FEEDBACK)
            if not result.artifacts.get("verified_B") or self.state["volume_mL"] <= 0:
                raise Halt("incomplete VERIFY_B")
            return
        self.require("base_stopped")
        if stage == "A_PICK":
            self.require("bottle_held", "grip_verified", "transport_ready")
            if not result.artifacts.get("origin") or not result.artifacts.get("arm"):
                raise Halt("incomplete grasp handoff")
        elif stage in ("TO_B", "RETURN_A"):
            self.require("base_moved", "within_tolerance", "localization_valid", "bottle_held")
            if self.state["base_station"] != ("B" if stage == "TO_B" else "A"):
                raise Halt("wrong station")
        elif stage == "ALIGN":
            self.require("alignment_valid", "return_path_clear", "readout_visible",
                         "bottle_held", "cylinder_stable_in_B")
        elif stage == "PLACE":
            self.require("at_origin", "bottle_stable", "gripper_clear")
            if self.state.get("bottle_held") is not False:
                raise Halt("release unconfirmed")
