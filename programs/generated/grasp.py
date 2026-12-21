from runtime.stage_result import Halt, Status


def run(ctx):
    color = ctx.task["target_color"]
    if ctx.state.get("bottle_held") is not False:
        raise Halt("initial grasp state uncertain")
    candidates = ctx.locate("grasp_candidates")
    for candidate in candidates:
        if candidate["color"] != color or candidate["feasible"] is not True:
            continue
        ctx.require("base_stopped", "localization_valid", "origin_verified")
        ctx.act("grasp", candidate_id=candidate["id"], color=color)
        return ctx.complete(origin=candidate["origin"], arm=candidate["arm"])
    raise Halt("no feasible target grasp", Status.REPLAN_REQUIRED)
