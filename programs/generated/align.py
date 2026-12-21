def run(ctx):
    rim = ctx.locate("rim")
    ctx.require("base_stopped", "bottle_held", "cylinder_stable_in_B",
                "empty_baseline", "localization_valid")
    ctx.act("align", rim=rim, arm=ctx.previous["A_PICK"]["artifacts"]["arm"])
    return ctx.complete(rim=rim)
