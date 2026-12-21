import json
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {1: ("blue", 40), 2: ("red", 30), 3: ("green", 20)}
STAGES = "A_PICK TO_B ALIGN POUR VERIFY_B RETURN_A DONE".split()


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    temp = path.with_name(uuid4().hex + ".tmp")
    temp.write_text(data + "\n")
    temp.replace(path)


class Runtime:
    """One writer per runtime directory. The backend owns live state and interlocks."""

    stages = STAGES

    def __init__(self, backend=None, validator=None, root=ROOT):
        self.backend = backend
        self.validator = validator
        self.directory = Path(root) / "runtime"
        self.calibration = read(Path(root) / "knowledge/calibration.json")
        self.task = read(self.directory / "task.json")

    def start(self, trial, *, metadata=None):
        if self.task["current_stage"]:
            raise RuntimeError("active trial")
        color, volume = TARGETS[trial]
        task = dict(run_id=uuid4().hex, trial=trial, target_color=color,
                    target_volume_ml=volume, current_stage=self.stages[0],
                    completed_stages=[], remaining_stages=self.stages.copy(), evidence={})
        if metadata:
            task["session"] = metadata
        save(self.directory / "task.json", task)
        self.task = task

    def refresh_state(self):
        def acquire(_):
            snapshot = self.backend.state()
            expected = dict(run_id=self.task["run_id"], trial=self.task["trial"],
                            phase=self.task["current_stage"],
                            calibration_id=self.calibration["calibration_id"])
            if any(snapshot[key] != value for key, value in expected.items()):
                raise ValueError("state belongs to another context")
            previous = read(self.directory / "state.json")
            if previous["run_id"] == snapshot["run_id"] and previous["sequence"] is not None:
                if snapshot["sequence"] <= previous["sequence"]:
                    raise ValueError("stale state")
            save(self.directory / "state.json", snapshot)
            return snapshot

        return self.call("refresh_state", {}, acquire)

    def finish_stage(self, stage, evidence, *, aborted=False):
        if not stage or stage != self.task["current_stage"] or not evidence:
            raise ValueError("expected current stage and evidence")
        task = read(self.directory / "task.json")
        if task != self.task:
            raise RuntimeError("stale task")
        task.pop("pending", None)
        task["evidence"][stage] = evidence
        if aborted:
            task["aborted_at"] = stage
            task["current_stage"] = None
        else:
            task["completed_stages"].append(task["remaining_stages"].pop(0))
            remaining = task["remaining_stages"]
            task["current_stage"] = remaining[0] if remaining else None
        save(self.directory / "task.json", task)
        self.task = task

    def call(self, action, params, operation, *, human_confirmation=False, redact=False):
        event = dict(run_id=self.task["run_id"], trial=self.task["trial"],
                     phase=self.task["current_stage"], action_id=uuid4().hex,
                     timestamp=time.time(), action=action, params=params,
                     human_confirmation=human_confirmation, exception=None, result=None)
        start = time.monotonic()
        try:
            result = operation(event["action_id"])
            json.dumps(result, allow_nan=False)
            event["result"] = {"approved": True} if redact else result
            return result
        except Exception as exc:
            event["exception"] = repr(exc)
            raise
        finally:
            event.update(duration_s=time.monotonic() - start, ended_at=time.time())
            with (self.directory / "history.jsonl").open("a") as log:
                log.write(json.dumps(event, default=str, ensure_ascii=False) + "\n")
