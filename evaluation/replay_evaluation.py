import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation
from runtime.program_registry import WORKFLOWS
from runtime.session import session
from runtime.stage_executor import run_task
from tools.geometry import position_distance
from tools.runtime import ROOT, TARGETS, read, save


def prepare(root, calibration):
    for directory in ("runtime", "knowledge", "experience/successful", "experience/failed"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    save(root / "runtime/task.json", {"current_stage": None})
    save(root / "runtime/state.json", {"run_id": None})
    save(root / "knowledge/calibration.json", calibration)
    save(root / "experience/index.json", [])


def simulated_calibration(trial, step_m=0.025):
    calibration = read(ROOT / "knowledge/calibration.json")
    # Synthetic joint coordinates for contract tests only.
    calibration["frames"]["joint_order"] = ["sim_1", "sim_2"]
    for arm, joints in (("left", [0.1, -0.2]), ("right", [-0.1, 0.2])):
        calibration["arms"][arm].update(home_joints_rad=joints, home_tolerance_rad=0.01,
                                        approach_ee_m=[0.1, 0, 0], lift_arm_m=[0, 0, 0.1])
    calibration["incremental"].update(
        approach_fraction=0.25, fine_step_m=min(0.005, step_m),
        max_step_m=step_m, max_rotation_rad=0.15, max_joint_step_rad=0.05,
        position_tolerance_m=0.001, rotation_tolerance_rad=0.005,
        max_target_shift_m=0.04, max_target_rotation_rad=0.2, stage_budget=96)
    calibration["calibration_id"] = f"fixture-approach-v2-{trial}-{step_m}"
    return calibration


def evaluate(root, backend, trial, *, workflow="pick"):
    with session(root, backend, OfflineValidator(), trial, workflow=workflow) as rt:
        result = run_task(rt)
        run_id = rt.task["run_id"]
    events = [e for e in map(json.loads, (root / "runtime/history.jsonl").read_text().splitlines())
              if e["run_id"] == run_id]
    stages = [e["result"] for e in events if e["action"] == "stage_result"]
    report = dict(run_id=run_id, status=result.status, reason=result.reason,
                  attempts=len(stages), reused=sum(s["reused"] for s in stages))
    report["actions"] = [e["params"].get("waypoint", e["action"]) for e in events
                         if e["action"] in ("open_gripper", "move_ee_absolute", "close_gripper", "return_home")]
    moves = (e["params"] for e in events if e["action"] == "move_ee_absolute")
    report["approach_steps_m"] = [position_distance(p["start_pose"], p["pose"]) for p in moves
                                  if p["waypoint"] in ("pregrasp", "grasp")]
    if result.status == "SUCCESS":
        report.update(result.artifacts[rt.stages[-1]]["artifacts"])
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", type=int, choices=TARGETS, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pick-only", dest="workflow", action="store_const", const="pick", help="只回放抓取阶段")
    mode.add_argument("--workflow", choices=WORKFLOWS)
    parser.set_defaults(workflow="pick")
    parser.add_argument("--record", type=Path, help="new directory for synthetic runs")
    parser.add_argument("--replay", type=Path, help="session root with runtime and knowledge")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        root = Path(temp)
        if args.replay:
            if not args.run_id or args.record:
                parser.error("replay requires --run-id and excludes --record")
            calibration = read(args.replay / "knowledge/calibration.json")
            history = args.replay / "runtime/history.jsonl"
            with history.open() as log:
                events = [e for e in map(json.loads, log)
                          if e["run_id"] == args.run_id and e["action"] != "stage_result"
                          and (args.workflow != "pick" or e["phase"] == "A_PICK")]
            if not events or events[0]["result"]["calibration_id"] != calibration["calibration_id"]:
                parser.error("missing recording or wrong calibration")
            prepare(root, calibration)
            backend = Replay(events)
            result = evaluate(root, backend, events[0]["trial"], workflow=args.workflow)
            if result["status"] == "SUCCESS" and next(backend.events, None):
                raise ValueError("unconsumed events")
        else:
            if args.record:
                args.record.mkdir()
                root = args.record
            prepare(root, simulated_calibration(args.trial))
            result = evaluate(root, Simulation(), args.trial, workflow=args.workflow)
        print(json.dumps(result))
        if result["status"] != "SUCCESS":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
