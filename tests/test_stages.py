import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from runtime.session import session
from runtime.stage_executor import run_stage, run_task
from runtime.stage_result import Status
from tools.perception import choose_increment
from tools.runtime import read


class StageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        prepare(self.root, simulated_calibration(1))

    def events(self):
        history = (self.root / "runtime/history.jsonl").read_text()
        return [e for e in map(json.loads, history.splitlines()) if e["action"] != "stage_result"]

    def test_replay_and_reuse(self):
        first = evaluate(self.root, Simulation(), 1)
        self.assertEqual((first["status"], first["reused"]), ("SUCCESS", 0))
        events = self.events()
        self.assertEqual(sum(e["action"] == "pour_increment" for e in events), 2)
        self.assertEqual(evaluate(self.root, Simulation(), 1)["reused"], 6)
        replay = evaluate(self.root, Replay(events), 1)
        self.assertEqual((replay["status"], replay["reused"]), ("SUCCESS", 0))
        events[2]["params"]["color"] = "red"
        self.assertEqual(evaluate(self.root, Replay(events), 1)["status"], "BLOCKED")

    def test_unknown_command_cannot_be_resent(self):
        class LostReply(Simulation):
            calls = 0

            def execute(self, plan, ticket):
                self.calls += 1
                super().execute(plan, ticket)
                raise TimeoutError("unknown execution")

        backend = LostReply()
        with session(self.root, backend, OfflineValidator(), 1) as rt:
            self.assertEqual(run_task(rt).status, Status.BLOCKED)
        with session(self.root, backend, OfflineValidator()) as rt:
            self.assertEqual(run_stage(rt).status, Status.BLOCKED)
            self.assertEqual(rt.task["current_stage"], "A_PICK")
        self.assertEqual(backend.calls, 1)
        self.assertFalse(read(self.root / "experience/index.json")[0]["success"])

    def test_validator_rejection(self):
        with session(self.root, Simulation(), None, 1) as rt:
            self.assertEqual(run_task(rt).status, Status.BLOCKED)
            self.assertFalse(rt.backend.data["bottle_held"])

    def test_missing_grasp_and_unstable_cylinder(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            data = rt.backend.data
            data["grasp_candidates"][0]["feasible"] = False
            self.assertEqual(run_stage(rt).status, Status.REPLAN_REQUIRED)
            data["grasp_candidates"][0]["feasible"] = True
            for _ in range(3):
                self.assertEqual(run_stage(rt).status, Status.SUCCESS)
            data["cylinder_stable_in_B"] = False
            self.assertEqual(run_task(rt).status, Status.BLOCKED)
            self.assertEqual(rt.task["current_stage"], "POUR")
            self.assertEqual(data["volume_mL"], 0)

    def test_no_gain(self):
        self.assertIsNone(choose_increment((37, 37), 40, [{"id": "large", "range_mL": [9, 10]}]))
