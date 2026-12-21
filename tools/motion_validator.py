import json


def validate_motion(rt, plan):
    def check(_):
        if not rt.validator or not plan["calibration_id"] or not plan["phase"]:
            raise RuntimeError("missing independent validator, calibration or active stage")
        ticket = rt.validator.validate(json.loads(json.dumps(plan, allow_nan=False)))
        if not isinstance(ticket, str) or not ticket.strip():
            raise RuntimeError("motion rejected")
        return ticket

    # Keep single-use execution credentials out of history.
    return rt.call("validate_motion", plan, check, redact=True)


def motion(rt, action, **params):
    def execute(action_id):
        plan = dict(action=action, params=params, action_id=action_id,
                    calibration_id=rt.calibration["calibration_id"],
                    run_id=rt.task["run_id"], phase=rt.task["current_stage"])
        ticket = validate_motion(rt, plan)
        result = rt.backend.execute(plan, ticket)
        if result.get("status") != "COMPLETED":
            raise RuntimeError(f"unconfirmed motion {result!r}")
        if hasattr(rt, "supervisor") and result.get("action_id") != action_id:
            raise RuntimeError("execution ID mismatch")
        return result

    return rt.call(action, params, execute)
