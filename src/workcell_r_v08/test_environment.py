"""Physical/support/feature provenance tests for the bounded v0.8 generator."""
import unittest
import numpy as np

from environment import FEATURE_NAMES, generate_episode, observations_for_query
from physics import nominal_robot, continuous_clearance


class EnvironmentTests(unittest.TestCase):
    def test_known_domain_continuity_and_declared_support(self):
        for domain in ("nominal", "joint_shift"):
            for seed in range(12):
                e = generate_episode(seed, domain, with_labels=False)
                self.assertLessEqual(e.motion_diagnostics["maximum_true_speed"], 2.5+1e-10)
                self.assertLessEqual(e.motion_diagnostics["maximum_absolute_z"], .08)
                self.assertLess(e.motion_diagnostics["position_continuity_residual"], 1e-10)
                self.assertLess(e.motion_diagnostics["velocity_continuity_residual"], 1e-10)
                self.assertEqual(e.sensor_diagnostics["bound_miss_count"], 0)
                self.assertEqual(e.map_diagnostics["old_bound_violations"], 0)
                self.assertEqual(e.map_diagnostics["revised_bound_violations"], 0)
                self.assertLess(e.map_diagnostics["normal_equation_residual"], 1e-9)
                graph = e.map_diagnostics
                self.assertTrue(graph["all_map_inputs_available_before_revision"])
                self.assertTrue(graph["cache_node_alignment"])
                self.assertLessEqual(max(graph["odom_edge_available_at"]), graph["revised_map_result_available_at"])
                self.assertLessEqual(graph["final_closure_available_at"], graph["revised_map_result_available_at"])
                np.testing.assert_array_equal(np.asarray(graph["node_observed_at"])[[5, 4, 3]],
                                              e.sensor_diagnostics["cache_capture_times"])

    def test_optional_stream_and_labels_do_not_change_features(self):
        full = generate_episode(25037, "joint_shift")
        light = generate_episode(25037, "joint_shift", with_labels=False, with_observations=False)
        np.testing.assert_array_equal(full.post_features, light.post_features)
        np.testing.assert_array_equal(full.pre_features, light.pre_features)
        np.testing.assert_array_equal(full.obstacle.positions, light.obstacle.positions)
        self.assertEqual(full.post_features.shape, (3, len(FEATURE_NAMES)))
        self.assertFalse(any("case" in n or "onset" in n or "true_error" in n for n in FEATURE_NAMES))
        self.assertIsNone(light.nominal_failure)
        self.assertEqual(len(full.observations)-len(light.observations), 101)

    def test_reinterpretation_preserves_capture_and_cue(self):
        e = generate_episode(25038, "nominal", with_labels=False, with_observations=False)
        for raw, revised in zip(e.query_histories[0], e.query_histories[1]):
            self.assertEqual(raw.capture_id, revised.capture_id)
            self.assertEqual(raw.captured_at, revised.captured_at)
            self.assertEqual(revised.available_at, .08)
        np.testing.assert_array_equal(e.post_features[0, 9:18], e.post_features[1, 9:18])
        self.assertNotIn(e.fresh_observation.capture_id, {o.capture_id for o in observations_for_query(e, 0)})
        self.assertIn(e.fresh_observation.capture_id, {o.capture_id for o in observations_for_query(e, 2)})
        self.assertTrue(all(o.available_at < 0 for o in e.observations_for_action(0)))
        self.assertTrue(all(o.available_at == .08 for o in e.observations_for_action(1)))

    def test_nominal_labels_and_censoring_share_actual_start(self):
        e = generate_episode(25039, "nominal", with_observations=False)
        self.assertTrue(np.all(e.nominal_hit_time[e.nominal_failure] >= 0))
        self.assertTrue(np.all(np.isinf(e.nominal_hit_time[~e.nominal_failure])))
        self.assertTrue(np.all(e.nominal_hit_time[e.nominal_failure] <= e.nominal_censor_time[e.nominal_failure]))
        np.testing.assert_array_equal(e.nominal_censor_time, 5.-e.query_starts)
        self.assertTrue(np.all(e.nominal_minimum[e.nominal_failure] < 0))
        reference = continuous_clearance(e.obstacle, nominal_robot(e.query_starts[2], e.dwell, vmax=.8), 0., 5., .4)
        self.assertAlmostEqual(e.nominal_minimum[2], reference["minimum_margin"], places=12)
        self.assertEqual(e.nominal_failure[2], reference["failed"])


if __name__ == "__main__":
    unittest.main()
