def run(ctx):
    origin = ctx.previous["A_PICK"]["artifacts"]["origin"]
    tray = ctx.locate("tray_A")
    ctx.require("base_stopped", "localization_valid", "slot_free", "bottle_held")
    ctx.act("place", tray=tray, origin=origin)
    return ctx.complete(origin=origin)
