from .motion_validator import motion


def navigate_to(rt, station):
    return motion(rt, "navigate_to", station=station)
