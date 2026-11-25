"""检查离线控制链、迟到动作以及观测丢失时的控制权。"""

import unittest
from dataclasses import replace

from agent.contracts import ActionChunk, Stage
from agent.demo import build_runner
from agent.task import STAGE_PLAN, TRIALS


class AgentTests(unittest.TestCase):
    def test_sequence(self):
        runner = build_runner()
        results = runner.run_sequence()
        self.assertEqual([ctx.trial for ctx in results], list(TRIALS))
        self.assertTrue(all(ctx.stage == Stage.DONE for ctx in results))
        for trial in TRIALS:
            completed = [e for e in runner.events if e["trial"] == trial.number
                         and e["event"] == "complete"]
            self.assertEqual([e["stage"] for e in completed], [s.value for s in STAGE_PLAN])
            self.assertEqual(completed[-1]["volume_ml"], trial.target_ml)

    def test_late_action_and_wrong_actuator(self):
        runner = build_runner()
        ctx = runner.fsm.enter(TRIALS[0], Stage.ALIGN)
        action = ActionChunk(ctx, "vla", "arm_gripper", ("离线对准",))
        runner.arbiter.handover(ctx)
        with self.assertRaises(ValueError):
            runner.arbiter.submit(replace(action, actuator="base"))
        runner.arbiter.handover(runner.fsm.enter(TRIALS[0], Stage.POUR))
        with self.assertRaises(ValueError):
            runner.arbiter.submit(action)

    def test_lost_volume_aborts_before_pouring(self):
        runner = build_runner()
        measure = runner.perception.measure

        def lose_volume(ctx, obs):
            result = measure(ctx, obs)
            return replace(result, volume_ml=None) if ctx.stage == Stage.POUR else result

        runner.perception.measure = lose_volume
        runner.reset_ready(TRIALS[0])
        self.assertEqual(runner.run_trial(TRIALS[0]).stage, Stage.ABORTED)
        self.assertFalse(any(e["event"] == "action" and e["stage"] == "pour" for e in runner.events))

    def test_unknown_alignment_requires_new_observation(self):
        runner = build_runner()
        measure = runner.perception.measure
        missed = False

        def miss_once(ctx, obs):
            nonlocal missed
            result = measure(ctx, obs)
            if ctx.stage == Stage.ALIGN and not missed:
                missed = True
                return replace(result, features={})
            return result

        runner.perception.measure = miss_once
        runner.reset_ready(TRIALS[0])
        self.assertEqual(runner.run_trial(TRIALS[0]).stage, Stage.DONE)
        events = [e["event"] for e in runner.events if e["stage"] == "align"]
        self.assertEqual(events, ["enter", "wait", "action", "complete"])

    def test_reset_declined(self):
        runner = build_runner()
        runner.reset_ready = lambda _: False
        self.assertEqual(runner.run_sequence(), [])
        self.assertEqual(runner.events, [])
