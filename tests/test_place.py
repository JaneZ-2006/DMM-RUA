import json
import unittest
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation, transform
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from place import plan_path
from runtime.session import session
from runtime.stage_executor import run_stage
from runtime.stage_result import Status
from tools.runtime import read


class PlaceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        prepare(self.root, simulated_calibration(2))

    def events(self):
        log = (self.root / "runtime/history.jsonl").read_text()
        return [e for e in map(json.loads, log.splitlines()) if e["action"] != "stage_result"]

    def test_rotated_grip_and_offset(self):
        goal = transform(1, 2, 3)
        grip = [[0, -1, 0, 0.5], [1, 0, 0, 0], [0, 0, 1, -0.25], [0, 0, 0, 1]]
        config = dict(approach_ee_m=[0.25, 0, 0], lift_arm_m=[0, 0, 0.5], home_joints_rad=[0.3])
        path = plan_path(transform(0, 0, 0), goal, grip, config)
        self.assertEqual(path.lower, [[0, 1, 0, 1], [-1, 0, 0, 2.5],
                                      [0, 0, 1, 3.25], [0, 0, 0, 1]])
        self.assertEqual(path.above[2][3], 3.75)
        self.assertEqual(path.retreat[1][3], 2.75)

    def test_place_only_and_replay(self):
        sim = Simulation("left")
        report = evaluate(self.root, sim, 2, workflow="place")
        self.assertEqual(report["status"], Status.SUCCESS)
        self.assertEqual([name for name, _ in groupby(report["actions"])],
                         ["above", "lower", "open_gripper", "retreat", "return_home"])
        self.assertEqual(sim.rt.task["completed_stages"], ["TABLE_PLACE"])
        self.assertIsNone(sim.rt.task["current_stage"])
        self.assertFalse(sim.data["bottle_held"])
        self.assertTrue(sim.data["gripper_clear"] and sim.data["bottle_stable"])
        path = read(self.root / "runtime/place_path.json")
        plans = [e["params"]["params"] for e in self.events() if e["action"] == "validate_motion"]
        self.assertEqual(len(plans), len(report["actions"]))
        self.assertGreater(len(plans), 5)
        self.assertTrue(all(p["arm"] == "left" for p in plans))
        for key in ("above", "lower", "retreat"):
            steps = [p for p in plans if p.get("waypoint") == key]
            self.assertGreater(len(steps), 1)
            self.assertEqual(steps[-1]["pose"], path[key])
        self.assertFalse(plans[-1]["maintain_grip"])
        self.assertEqual(sim.data["arm_joints_rad"]["left"], path["home_joints_rad"])
        replay = evaluate(self.root, Replay(self.events()), 2, workflow="place")
        self.assertEqual(replay["status"], Status.SUCCESS)

    def test_handoff_uses_latest_table_observation(self):
        with session(self.root, Simulation(), OfflineValidator(), 2, workflow="pick-place") as rt:
            pick = run_stage(rt)
            self.assertEqual(pick.status, Status.SUCCESS)
            rt.backend.data["table_target"]["T_arm_bottle"] = transform(0.5, 0.25, 0)
            placed = run_stage(rt)
            self.assertEqual(placed.status, Status.SUCCESS)
            for key in ("arm", "color", "candidate_id"):
                self.assertEqual(placed.artifacts[key], pick.artifacts[key])
            self.assertEqual(read(rt.directory / "place_path.json")["lower"][1][3], 0.25)
            self.assertEqual(rt.task["completed_stages"], ["A_PICK", "TABLE_PLACE"])

    def test_wrong_bottle_stops_handoff(self):
        with session(self.root, Simulation(), OfflineValidator(), 2, workflow="pick-place") as rt:
            self.assertEqual(run_stage(rt).status, Status.SUCCESS)
            rt.backend.data["held_bottle"]["candidate_id"] = "other"
            self.assertEqual(run_stage(rt).status, Status.BLOCKED)
            self.assertTrue(rt.backend.data["bottle_held"])
            self.assertEqual([e["action"] for e in self.events() if e["phase"] == "TABLE_PLACE"],
                             ["refresh_state"])

    def test_missing_target_and_budget_allow_replan_before_motion(self):
        with session(self.root, Simulation(), OfflineValidator(), 2, workflow="place") as rt:
            self.assertEqual(run_stage(rt, budget=4).status, Status.REPLAN_REQUIRED)
            del rt.backend.data["table_target"]
            self.assertEqual(run_stage(rt).status, Status.REPLAN_REQUIRED)
            self.assertNotIn("pending", rt.task)
            self.assertEqual([e["action"] for e in self.events()], ["refresh_state"] * 3)

    def test_failed_feedback_stops_without_retry(self):
        class FaultyPlace(Simulation):
            def bind(self, rt):
                super().bind(rt)
                if step == "start":
                    self.data.update(fault)

            def execute(self, plan, ticket):
                result = super().execute(plan, ticket)
                if plan["params"].get("waypoint", plan["action"]) == step:
                    self.data.update(fault)
                return result

        for step, fault in [
            ("start", dict(bottle_held=False)),
            ("start", dict(slot_free=False)),
            ("start", dict(arm_joints_rad={"right": [1, 1]})),
            ("above", dict(slot_free=False)),
            ("above", dict(slip_free=False)),
            ("above", dict(table_target={"id": "other"})),
            ("lower", dict(bottle_supported=False)),
            ("lower", dict(at_target=False)),
            ("open_gripper", dict(bottle_held=True)),
            ("open_gripper", dict(bottle_stable=False)),
            ("retreat", dict(gripper_clear=False)),
            ("return_home", dict(arm_joints_rad={"right": [1, 1]})),
            ("return_home", dict(upright=False)),
        ]:
            with self.subTest(step=step, fault=fault), TemporaryDirectory() as directory:
                root = Path(directory)
                prepare(root, simulated_calibration(2))
                report = evaluate(root, FaultyPlace(), 2, workflow="place")
                self.assertEqual(report["status"], Status.BLOCKED)
                self.assertEqual((["start"] + report["actions"])[-1], step)
                self.assertLessEqual(report["actions"].count("open_gripper"), 1)
                self.assertEqual(read(root / "runtime/task.json")["pending"]["stage"], "TABLE_PLACE")
