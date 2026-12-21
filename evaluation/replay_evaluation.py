import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation
from evaluation.program_reuse import summarize
from runtime.session import session
from runtime.stage_executor import run_task
from tools.runtime import ROOT, TARGETS, read, save


def prepare(root, calibration):
    for directory in ("runtime", "knowledge", "experience/successful", "experience/failed"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    save(root / "runtime/task.json", {"current_stage": None})
    save(root / "runtime/state.json", {"run_id": None})
    save(root / "knowledge/calibration.json", calibration)
    save(root / "experience/index.json", [])


def simulated_calibration(trial):
    calibration = read(ROOT / "knowledge/calibration.json")
    dose = TARGETS[trial][1] / 2
    calibration.update(calibration_id=f"fixture-{trial}",
                       pour_profiles=[dict(id="sample", range_mL=[dose, dose])])
    return calibration


def evaluate(root, backend, trial):
    with session(root, backend, OfflineValidator(), trial) as rt:
        result = run_task(rt)
        run_id = rt.task["run_id"]
    events = [e for e in map(json.loads, (root / "runtime/history.jsonl").read_text().splitlines())
              if e["run_id"] == run_id]
    return dict(run_id=run_id, status=result.status, reason=result.reason, **summarize(events))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", type=int, choices=TARGETS, default=1)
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
                          if e["run_id"] == args.run_id and e["action"] != "stage_result"]
            if not events or events[0]["result"]["calibration_id"] != calibration["calibration_id"]:
                parser.error("missing recording or wrong calibration")
            prepare(root, calibration)
            backend = Replay(events)
            result = evaluate(root, backend, events[0]["trial"])
            if result["status"] == "SUCCESS" and next(backend.events, None):
                raise ValueError("unconsumed events")
        else:
            if args.record:
                args.record.mkdir()
                root = args.record
            prepare(root, simulated_calibration(args.trial))
            result = evaluate(root, Simulation(), args.trial)
            if result["status"] == "SUCCESS":
                print(json.dumps(result))
                result = evaluate(root, Simulation(), args.trial)
        print(json.dumps(result))
        if result["status"] != "SUCCESS":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
