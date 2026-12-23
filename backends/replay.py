from backends.simulation import OfflineBackend


class Replay(OfflineBackend):
    """Follow one recorded execution. Reject divergent decisions."""

    mode = "replay"

    def __init__(self, events):
        self.events = iter(events)
        self.ids = {}

    def next_event(self):
        event = next(self.events, None)
        if not event or event["phase"] != self.rt.task["current_stage"] or event["exception"]:
            raise ValueError("missing, failed or out-of-phase recorded event")
        return event

    def state(self):
        event = self.next_event()
        if event["action"] != "refresh_state":
            raise ValueError("unexpected observation")
        state = event["result"].copy()
        if state.get("action_id"):
            state["action_id"] = self.ids[state["action_id"]]
        # A_PICK binds its first command to the original observation sequence.
        return dict(self.snapshot(state), sequence=state["sequence"])

    def get_ee_pose(self, arm):
        event = self.next_event()
        if event["action"] != "get_ee_pose" or event["params"]["arm"] != arm:
            raise ValueError("unexpected end-effector observation")
        return event["result"]

    def execute(self, plan, ticket):
        self.rt.validator.consume(plan, ticket)
        validation = self.next_event()
        event = self.next_event()
        if (validation["action"] != "validate_motion" or event["action"] != plan["action"]
                or event["params"] != plan["params"] or event["result"]["status"] != "COMPLETED"):
            raise ValueError("action diverged from recording")
        self.ids[event["action_id"]] = plan["action_id"]
        return dict(status="COMPLETED", action_id=plan["action_id"])
