from runtime.stage_result import Halt, Status
from tools.perception import band, choose_increment, volume_interval


def run(ctx):
    target = ctx.task["target_volume_ml"]
    while True:
        ctx.locate("reading_valid")
        ctx.require("base_stopped", "bottle_held", "upright", "flow_stopped",
                    "liquid_settled", "cylinder_stable_in_B", "reading_valid")
        interval = volume_interval(ctx.state)
        if band(interval, target) == 5:
            reason = "in_tolerance"
            break
        if ctx.state["volume_mL"] == 0 and interval[1] >= target:
            raise Halt("unusable readout uncertainty")
        if interval[1] >= target:
            reason = "risk_of_overfill"
            break
        ctx.require("alignment_valid", "return_path_clear")
        profiles = [p for p in ctx.calibration["pour_profiles"]
                    if p["id"] in ctx.state["applicable_profiles"]]
        if not profiles:
            raise Halt("no applicable pour calibration", Status.REPLAN_REQUIRED)
        profile = choose_increment(interval, target, profiles)
        if profile is None:
            if ctx.state["volume_mL"] == 0:
                raise Halt("no improving first dose", Status.REPLAN_REQUIRED)
            reason = "no_reliable_improvement"
            break
        ctx.act("pour_increment", profile_id=profile)
    return ctx.complete(verified_B=True, interval=list(interval),
                        volume_mL=ctx.state["volume_mL"], stop_reason=reason)
