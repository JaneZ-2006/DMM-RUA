"""验证预测回正、停流复测和单次补倒。"""

import unittest

from agent.contracts import Measurements, Observation, Stage
from agent.pouring import PourTilt, QuantitativePouringController
from agent.task import TRIALS, TaskFSM


class PouringTests(unittest.TestCase):
    def setUp(self):
        self.context = TaskFSM().enter(TRIALS[1], Stage.POUR)
        self.controller = QuantitativePouringController(
            effective_delay_s=0.4, residual_drip_ml=0.2,
            coarse_tilt_rad=0.6, fine_tilt_rad=0.3, tilt_step_rad=0.3,
        )

    def _step(self, stamp, volume, *, upright=False, stable=False):
        observation = Observation(stamp, {}, {})
        measurements = Measurements(stamp, volume, {"bottle_upright": upright, "volume_stable": stable})
        return self.controller.step(self.context, observation, measurements)

    def test_predictive_return_waits_for_stable_volume(self):
        start = self._step(10.0, 27.25, upright=True, stable=True)
        self.assertEqual(start.steps, (PourTilt(0.3),))

        # 流量为 4 mL/s，预计续流 1.8 mL，当前读数尚未到 30 mL。
        returned = self._step(10.25, 28.25)
        self.assertEqual(returned.steps, (PourTilt(0.0),))
        self.assertIsNone(self._step(10.375, 29.9, upright=True))
        self.assertEqual(self._step(10.5, 30.2, upright=True, stable=True), "complete")

    def test_rechecks_after_a_single_fine_top_up(self):
        self._step(10.0, 27.25, upright=True, stable=True)
        self._step(10.25, 28.25)
        top_up = self._step(10.5, 29.0, upright=True, stable=True)
        self.assertEqual(top_up.steps, (PourTilt(0.3),))

        returned = self._step(10.75, 29.375)
        self.assertEqual(returned.steps, (PourTilt(0.0),))
        self.assertEqual(self._step(11.0, 29.4, upright=True, stable=True), "complete")
