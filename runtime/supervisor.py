from threading import Event, Thread

from runtime.stage_result import Halt


class Supervisor:
    """Keep the same backend lease while a stage or planner is busy."""

    def __init__(self, backend):
        self.backend = backend
        self.stop = Event()
        self.error = None
        self.thread = None

    def start(self):
        if self.backend.mode == "real":
            if not self.backend.heartbeat_s > 0:
                raise Halt("missing heartbeat interval")
            self.backend.heartbeat()
            self.thread = Thread(target=self.monitor, daemon=True)
            self.thread.start()

    def monitor(self):
        while not self.stop.wait(self.backend.heartbeat_s):
            try:
                self.backend.heartbeat()
            except Exception as exc:
                self.error = exc
                self.backend.stop()
                return

    def check(self):
        if self.error:
            raise Halt(f"session lost: {self.error}")

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join()
