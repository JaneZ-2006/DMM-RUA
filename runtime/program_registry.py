from hashlib import sha256
from pathlib import Path

from tools.runtime import ROOT, read
from runtime.stage_result import Halt, Status

PROGRAMS = {"A_PICK": "grasp", "TABLE_PLACE": "table_place"}

WORKFLOWS = {
    "pick": ["A_PICK"],
    "place": ["TABLE_PLACE"],
    "pick-place": ["A_PICK", "TABLE_PLACE"],
}


def resolve(rt, stage, matches):
    name = PROGRAMS[stage]
    if rt.backend.mode == "real":
        directory = rt.directory.parent / "programs/validated"
        manifest = directory / "index.json"
        entry = read(manifest).get(stage) if manifest.exists() else None
        if not entry or rt.calibration["calibration_id"] not in entry["calibrations"]:
            raise Halt("stage needs validated program", Status.REPLAN_REQUIRED)
        path = directory / (name + ".py")
        expected = entry["sha256"]
    else:
        path = ROOT / "programs/generated" / (name + ".py")
        expected = sha256(path.read_bytes()).hexdigest()
    for folder in matches:
        cached = folder / "program.py"
        if cached.is_file() and sha256(cached.read_bytes()).hexdigest() == expected:
            return cached, expected, True
    return path, expected, False


def load(path: Path, expected, *, source=None):
    if source is None:
        source = path.read_bytes()
    if sha256(source).hexdigest() != expected:
        raise Halt("program revision mismatch")
    namespace = {"__name__": "stage_program", "__file__": str(path)}
    exec(compile(source, str(path), "exec"), namespace)
    return namespace["run"]
