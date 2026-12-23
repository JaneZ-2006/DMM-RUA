from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path

from runtime.program_registry import WORKFLOWS
from tools.runtime import Runtime


@contextmanager
def session(root, backend, validator, trial=None, *, through=None, workflow="pick"):
    """Run the selected workflow or its prefix ending at the named stage."""
    if backend.mode not in ("real", "simulation", "replay"):
        raise ValueError("unknown execution mode")
    with (Path(root) / "runtime/.session.lock").open("a") as lock:
        flock(lock, LOCK_EX | LOCK_NB)
        rt = Runtime(backend, validator, root, stages=WORKFLOWS[workflow])
        if through is not None:
            rt.stages = rt.stages[:rt.stages.index(through) + 1]
        metadata = dict(mode=backend.mode, calibration_id=rt.calibration["calibration_id"])
        if backend.mode == "real" and (not metadata["calibration_id"] or not validator):
            raise ValueError("missing real calibration or independent validator")
        if trial is not None:
            rt.start(trial, metadata=metadata)
        if rt.task.get("session") != metadata:
            raise ValueError("session mode or calibration changed")
        remaining = rt.task["remaining_stages"]
        if (not remaining or rt.task["current_stage"] != remaining[0]
                or rt.task["completed_stages"] + remaining != rt.stages):
            raise ValueError("expected an active task matching the selected stages")
        with backend:
            backend.bind(rt)
            try:
                rt.supervisor.start()
                yield rt
            finally:
                rt.supervisor.close()
