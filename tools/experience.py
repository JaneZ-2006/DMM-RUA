import shutil
import time
from contextlib import contextmanager
from uuid import uuid4

from .runtime import read, save


def retrieve(rt, task, obj, success=True):
    root = rt.directory.parent / "experience"
    calibration = rt.calibration["calibration_id"]
    if not calibration:
        return []
    return [root / entry["path"] for entry in reversed(read(root / "index.json"))
            if entry["task"] == task and entry["object"] == obj
            and entry["success"] is success and entry["calibration_id"] == calibration]


@contextmanager
def attempt(rt, task, obj, program, before):
    root = rt.directory.parent / "experience"
    identifier = uuid4().hex
    folder = root / (".pending-" + identifier)
    folder.mkdir()
    shutil.copyfile(program, folder / "program.py")
    shutil.copyfile(rt.directory / "state.json", folder / "state.json")
    shutil.copyfile(before["rgb"], folder / "before.jpg")
    save(folder / "task.json", rt.task)
    outcome = dict(success=False, after=None, lessons=[])
    start = time.monotonic()
    try:
        yield outcome
        if outcome["success"] is True and not outcome["after"]:
            raise ValueError("success requires after frame")
    except BaseException as exc:
        outcome.update(success=False, exception=repr(exc))
        raise
    finally:
        success = outcome["success"] is True
        path = ("successful/" if success else "failed/") + identifier
        entry = dict(path=path, task=task, object=obj, success=success,
                     run_id=rt.task["run_id"], calibration_id=rt.calibration["calibration_id"])
        after = outcome.get("after")
        if after:
            shutil.copyfile(after["rgb"], folder / "after.jpg")
        save(folder / "metadata.json", dict(**entry, initial_state="state.json",
             program="program.py", observation_before="before.jpg",
             observation_after="after.jpg" if after else None, before=before, after=after,
             execution_time_s=time.monotonic() - start, lessons=outcome["lessons"],
             exception=outcome.get("exception")))
        index = root / "index.json"
        entries = read(index)
        folder.rename(root / path)
        save(index, entries + [entry])
