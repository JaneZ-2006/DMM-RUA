def travel(ctx, station):
    ctx.require("bottle_held", "transport_ready", "localization_valid")
    ctx.act("navigate_to", station=station)
    return ctx.complete(station=station)
