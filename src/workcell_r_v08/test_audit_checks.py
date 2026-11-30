"""Small independent oracles target continuous geometry and policy leakage."""
import unittest

import numpy as np

from audit_checks import independent_clearance, audit_runtime_result
from physics import PiecewiseTrajectory, continuous_clearance
from runtime import Observation, RuntimeConfig, PolicySpec, evaluate_policy


class IndependentAuditTests(unittest.TestCase):
    def test_quadratic_between_endpoint_collision(self):
        # x(t)=1-4t+4t^2 has x(0)=x(1)=1 but reaches x(.5)=0.
        moving = PiecewiseTrajectory.from_accelerations([0., 1.], [1., 0., 0.],
                                                       [-4., 0., 0.], [[8., 0., 0.]])
        stationary = PiecewiseTrajectory.stationary(0., 1., [0., 0., 0.])
        actual = continuous_clearance(moving, stationary, radius=.4)
        audit = independent_clearance(moving, stationary, 0., 1., .4)
        self.assertTrue(actual["failed"])
        self.assertAlmostEqual(audit["minimum_margin"], -.4, places=10)
        self.assertAlmostEqual(actual["minimum_margin"], audit["minimum_margin"], places=9)
        self.assertAlmostEqual(actual["first_violation"], audit["first_violation"], places=10)

    def test_obstacle_truth_change_cannot_change_controller_decisions(self):
        config = RuntimeConfig()
        observations = [Observation("capture", 0., 0., np.array([3., 0., 0.]), .01)]
        policy = PolicySpec("causal", True, True, False, .1)
        distant_truth = PiecewiseTrajectory.stationary(0., config.horizon, [3., 0., 0.])
        dangerous_truth = PiecewiseTrajectory.stationary(0., config.horizon, [0., 0., 0.])
        first = evaluate_policy(distant_truth, observations, .1, .5, policy, config)
        second = evaluate_policy(dangerous_truth, observations, .1, .5, policy, config)
        self.assertEqual(first["trace"], second["trace"])
        self.assertEqual(first["started"], second["started"])
        self.assertEqual(first["aborted"], second["aborted"])
        np.testing.assert_array_equal(first["robot_trajectory"].knots, second["robot_trajectory"].knots)
        np.testing.assert_array_equal(first["robot_trajectory"].positions, second["robot_trajectory"].positions)
        for result, truth in [(first, distant_truth), (second, dangerous_truth)]:
            self.assertTrue(audit_runtime_result(result, truth, observations, config)["passed"])

    def test_random_piecewise_acceleration_geometry_agrees(self):
        rng = np.random.default_rng(880501)
        for _ in range(30):
            first = PiecewiseTrajectory.from_accelerations([0., .17, .51, 1.], rng.normal(size=3),
                                                          rng.normal(size=3), rng.normal(size=(3, 3)))
            second = PiecewiseTrajectory.from_accelerations([0., .29, .73, 1.], rng.normal(size=3),
                                                           rng.normal(size=3), rng.normal(size=(3, 3)))
            actual = continuous_clearance(first, second, radius=.4)
            audit = independent_clearance(first, second, 0., 1., .4)
            self.assertAlmostEqual(actual["minimum_margin"], audit["minimum_margin"], places=9)
            self.assertEqual(actual["failed"], audit["failed"])
            if actual["first_violation"] is not None:
                self.assertAlmostEqual(actual["first_violation"], audit["first_violation"], places=8)


if __name__ == "__main__":
    unittest.main()
