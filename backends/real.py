class RealBackend:
    """Adapter for a site-provided context-managed controller and its own interlocks."""

    mode = "real"

    def __init__(self, controller, heartbeat_s):
        self.controller = controller
        self.heartbeat_s = heartbeat_s

    def __enter__(self):
        self.device = self.controller.__enter__()
        return self

    def __exit__(self, *args):
        self.controller.__exit__(*args)

    def bind(self, rt):
        self.runtime = rt
        self.device.bind(rt.task["run_id"], rt.task["trial"], rt.calibration)

    def heartbeat(self):
        self.device.heartbeat()

    def stop(self):
        self.device.stop()

    def state(self):
        return self.device.state(self.runtime.task["current_stage"])

    def execute(self, plan, ticket):
        self.runtime.supervisor.check()
        return self.device.execute(plan, ticket)

    def capture(self, camera):
        return self.device.capture(camera)

    def get_ee_pose(self, arm):
        return self.device.get_ee_pose(arm)
