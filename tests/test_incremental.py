import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.replay import Replay
from backends.simulation import OfflineValidator, Simulation, transform
from evaluation.replay_evaluation import evaluate, prepare, simulated_calibration
from runtime.session import session
from runtime.stage_executor import run_stage
from runtime.stage_result import Status
from tools.geometry import pose_error, pose_step
from tools.runtime import read


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.calibration = simulated_calibration(1)
        prepare(self.root, self.calibration)

    def events(self):
        log = (self.root / "runtime/history.jsonl").read_text()
        return [e for e in map(json.loads, log.splitlines()) if e["action"] != "stage_result"]

    def steps(self, waypoint):
        return [e["params"] for e in self.events() if e["params"].get("waypoint") == waypoint]

    def test_step_size_tapers_only_on_bottle_approach(self):
        result = evaluate(self.root, Simulation(), 1, workflow="pick-place")
        self.assertEqual(result["status"], Status.SUCCESS)
        approach = self.steps("pregrasp") + self.steps("grasp")
        lengths = [pose_error(p["start_pose"], p["pose"])[0] for p in approach]
        self.assertEqual(result["approach_steps_m"], lengths)
        self.assertAlmostEqual(lengths[0], 0.025)
        self.assertTrue(all(a >= b - 1e-10 for a, b in zip(lengths, lengths[1:])))
        self.assertAlmostEqual(lengths[-2], 0.005)
        self.assertLess(lengths[-1], 0.005)
        self.assertEqual(approach[-1]["pose"], approach[-1]["goal"])
        for waypoint in ("lift", "above", "lower", "retreat"):
            for step in self.steps(waypoint):
                self.assertEqual(step["step_limit_m"], 0.025)

    def test_step_size_uses_updated_grasp_distance(self):
        class CloserBottle(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint") == "grasp":
                    self.data["grasp_candidates"][0]["grasp"][0][3] = 0.29
                return reply

        result = evaluate(self.root, CloserBottle(), 1)
        self.assertEqual(result["status"], Status.SUCCESS)
        second = self.steps("grasp")[1]
        self.assertAlmostEqual(second["start_pose"][0][3], 0.225)
        self.assertAlmostEqual(second["step_limit_m"], (0.29 - 0.225) / 4)
        self.assertAlmostEqual(self.steps("grasp")[-1]["pose"][0][3], 0.29)

    def test_feedback_changes_next_start_and_goal(self):
        class Drift(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint") == "pregrasp" and not hasattr(self, "shifted"):
                    self.shifted = True
                    self.ee_pose = transform(0.0245, 0, 0)
                    self.data["grasp_candidates"][0]["grasp"][1][3] = 0.015
                return reply

        result = evaluate(self.root, Drift(), 1)
        self.assertEqual(result["status"], Status.SUCCESS)
        first, second = self.steps("pregrasp")[:2]
        self.assertAlmostEqual(first["pose"][0][3], 0.025)
        self.assertAlmostEqual(second["start_pose"][0][3], 0.0245)
        self.assertGreater(second["pose"][1][3], 0)
        self.assertEqual(self.steps("grasp")[-1]["pose"][1][3], 0.015)
        self.assertEqual(self.steps("lift")[-1]["pose"], transform(0.3, 0.015, 0.1))
        self.assertEqual(result["actions"].count("close_gripper"), 1)
        self.assertEqual(evaluate(self.root, Replay(self.events()), 1)["status"], Status.SUCCESS)

    def test_table_observation_updates_before_release(self):
        class Drift(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint") == "above":
                    self.data["table_target"]["T_arm_bottle"][1][3] = 0.12
                return reply

        result = evaluate(self.root, Drift(), 1, workflow="place")
        self.assertEqual(result["status"], Status.SUCCESS)
        self.assertEqual(self.steps("above")[1]["goal"][1][3], 0.12)
        self.assertEqual(self.steps("lower")[-1]["pose"][1][3], 0.12)
        self.assertEqual(self.steps("retreat")[-1]["pose"][1][3], 0.12)
        self.assertEqual(result["target"]["T_arm_bottle"][1][3], 0.12)
        self.assertEqual(result["actions"].count("open_gripper"), 1)

    def test_each_step_has_current_observation_and_limits(self):
        result = evaluate(self.root, Simulation("left"), 1, workflow="pick-place")
        self.assertEqual(result["status"], Status.SUCCESS)
        limits = self.calibration["incremental"]
        count = 0
        for e in self.events():
            if e["action"] == "refresh_state":
                sequence = e["result"]["sequence"]
            if e["action"] != "validate_motion":
                continue
            count += 1
            plan = e["params"]
            p = plan["params"]
            self.assertEqual(p["source_sequence"], sequence)
            if plan["action"] == "move_ee_absolute":
                d, a = pose_error(p["start_pose"], p["pose"])
                self.assertLessEqual(d, p["step_limit_m"] + 1e-10)
                self.assertLessEqual(p["step_limit_m"], limits["max_step_m"])
                self.assertLessEqual(a, limits["max_rotation_rad"] + 1e-10)
            if plan["action"] == "return_home":
                self.assertEqual(p["maintain_grip"], plan["phase"] == "A_PICK")
                for start, end in zip(p["start_joints_rad"], p["joints_rad"]):
                    self.assertLessEqual(abs(start - end), limits["max_joint_step_rad"] + 1e-10)
        self.assertEqual(count, len(result["actions"]))

    def test_rotation_and_translation_converge_even_at_half_turn(self):
        goal = [[-1, 0, 0, 0.15], [0, -1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
        actual = transform(0, 0, 0)
        for _ in range(20):
            next_pose, final = pose_step(actual, goal, 0.02, 0.2)
            d, a = pose_error(actual, next_pose)
            self.assertLessEqual(d, 0.02 + 1e-10)
            self.assertLessEqual(a, 0.2 + 1e-10)
            self.assertAlmostEqual(math.hypot(*next_pose[0][:3]), 1)
            actual = next_pose
            if final:
                break
        self.assertEqual(actual, goal)

    def test_lost_target_jump_and_stalled_arm_stop(self):
        class Fault(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint") == "pregrasp":
                    if fault == "lost":
                        self.data["grasp_candidates"] = []
                    elif fault == "jump":
                        self.data["grasp_candidates"][0]["grasp"][0][3] = 0.6
                    else:
                        self.ee_pose = transform(0, 0, 0)
                return reply

        for fault in ("lost", "jump", "stalled"):
            with self.subTest(fault=fault), TemporaryDirectory() as folder:
                root = Path(folder)
                prepare(root, self.calibration)
                result = evaluate(root, Fault(), 1)
                self.assertEqual(result["status"], Status.BLOCKED)
                self.assertEqual(result["actions"], ["open_gripper", "pregrasp"])
                self.assertIn("pending", read(root / "runtime/task.json"))

    def test_early_support_stops_without_opening(self):
        class Contact(Simulation):
            def execute(self, plan, ticket):
                reply = super().execute(plan, ticket)
                if plan["params"].get("waypoint") == "lower":
                    self.data["bottle_supported"] = True
                return reply

        result = evaluate(self.root, Contact(), 1, workflow="place")
        self.assertEqual(result["status"], Status.BLOCKED)
        self.assertNotIn("open_gripper", result["actions"])
        self.assertEqual(result["actions"].count("lower"), 1)

    def test_fine_approach_is_included_in_budget_before_opening(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            result = run_stage(rt, budget=20)
            self.assertEqual(result.status, Status.REPLAN_REQUIRED)
            self.assertNotIn("pending", rt.task)
            self.assertFalse(any(e["action"] == "open_gripper" for e in self.events()))

    def test_budget_exhaustion_during_motion_keeps_pending(self):
        with session(self.root, Simulation(), OfflineValidator(), 1) as rt:
            result = run_stage(rt, budget=26)
            self.assertEqual(result.status, Status.BLOCKED)
            self.assertIn("budget", result.reason)
            self.assertIn("pending", rt.task)
            self.assertTrue(rt.backend.data["bottle_held"])
            self.assertEqual(run_stage(rt).reason, "unresolved prior attempt")
