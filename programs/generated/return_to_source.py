from tools.transport import travel
from runtime.stage_result import Halt


def run(ctx):
    if not ctx.previous["POUR"]["artifacts"].get("verified_B"):
        raise Halt("missing VERIFY_B")
    ctx.require("cylinder_stable_in_B", "flow_stopped", "upright")
    return travel(ctx, "A")
