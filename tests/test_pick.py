import json
import unittest
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation, transform
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from pick import plan_path
from runtime.session import session
from runtime.stage_executor import run_stage
from runtime.stage_result import Status
from tools.runtime import read


class PickTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        prepare(self.root, simulated_calibration(1))

    def events(self):
        log = (self.root / "runtime/history.jsonl").read_text()
        return [e for e in map(json.loads, log.splitlines()) if e["action"] != "stage_result"]

    def test_approach_in_ee_frame_lift_in_arm_frame(self):
        grasp = [[0, -1, 0, 1], [1, 0, 0, 2], [0, 0, 1, 3], [0, 0, 0, 1]]
        config = dict(approach_ee_m=[0.5, 0, 0], lift_arm_m=[0, 0.25, 0], home_joints_rad=[0.3])
        path = plan_path(transform(0, 0, 0), grasp, config)
        self.assertEqual([row[3] for row in path.pregrasp[:3]], [1, 1.5, 3])
        self.assertEqual([row[3] for row in path.lift[:3]], [1, 2.25, 3])
        self.assertEqual(grasp[1][3], 2)
        for pose in (path.pregrasp, path.lift):
            self.assertEqual([row[:3] for row in pose], [row[:3] for row in grasp])

    def test_pick_only_and_replay(self):
        class MidStream(Simulation):
            def bind(self, rt):
                super().bind(rt)
                self.sequence = 100

        sim = MidStream("left")
        result = evaluate(self.root, sim, 1)
        self.assertEqual(result["status"], Status.SUCCESS)
        self.assertEqual(result["arm"], "left")
        self.assertEqual([name for name, _ in groupby(result["actions"])],
                         ["open_gripper", "pregrasp", "grasp", "close_gripper", "lift", "return_home"])
        self.assertTrue(sim.data["bottle_held"])
        self.assertFalse(sim.data["gripper_open"])
        self.assertEqual(sim.rt.task["completed_stages"], ["A_PICK"])
        self.assertIsNone(sim.rt.task["current_stage"])
        events = self.events()
        plans = [e["params"] for e in events if e["action"] == "validate_motion"]
        self.assertEqual(len(plans), len(result["actions"]))
        self.assertGreater(len(plans), 6)
        self.assertTrue(all(p["params"]["arm"] == "left" for p in plans))
        path = read(self.root / "runtime/pick_path.json")
        self.assertEqual(path["source_sequence"], 101)
        for key in ("pregrasp", "grasp", "lift"):
            steps = [p["params"] for p in plans if p["params"].get("waypoint") == key]
            self.assertGreater(len(steps), 1)
            self.assertEqual(steps[-1]["pose"], path[key])
        self.assertTrue(plans[-1]["params"]["maintain_grip"])
        self.assertEqual(plans[-1]["params"]["joints_rad"], path["home_joints_rad"])
        self.assertEqual(evaluate(self.root, Replay(events), 1)["status"], Status.SUCCESS)

    def test_not_at_home_blocks_before_open(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            rt.backend.data["arm_joints_rad"]["right"][0] += 0.5
            result = run_stage(rt)
            self.assertEqual(result.status, Status.BLOCKED)
            self.assertIn("home tolerance", result.reason)
            self.assertEqual([e["action"] for e in self.events()], ["refresh_state"])

    def test_existing_load_never_opens_gripper(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            rt.backend.data["bottle_held"] = True
            self.assertEqual(run_stage(rt).status, Status.BLOCKED)
            self.assertEqual([e["action"] for e in self.events()], ["refresh_state"])

    def test_insufficient_budget_never_starts_motion(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            self.assertEqual(run_stage(rt, budget=5).status, Status.REPLAN_REQUIRED)
            self.assertNotIn("pending", rt.task)
            self.assertEqual([e["action"] for e in self.events()], ["refresh_state"])

    def test_stop_on_failed_feedback(self):
        class FaultyPick(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint", plan["action"]) == step:
                    self.data.update(fault)
                return reply

        for step, fault in [
            ("grasp", dict(grasp_aligned=False)),
            ("close_gripper", dict(gripper_contact=False)),
            ("lift", dict(bottle_held=False)),
            ("lift", dict(slip_free=False)),
            ("return_home", dict(arm_joints_rad={"right": [1, 1]})),
            ("return_home", dict(bottle_held=False)),
        ]:
            with self.subTest(step=step, fault=fault), TemporaryDirectory() as directory:
                root = Path(directory)
                prepare(root, simulated_calibration(1))
                report = evaluate(root, FaultyPick(), 1)
                self.assertEqual(report["status"], Status.BLOCKED)
                self.assertEqual(report["actions"][-1], step)
                self.assertEqual(report["actions"].count("open_gripper"), 1)
                self.assertEqual(read(root / "runtime/task.json")["pending"]["stage"], "A_PICK")
