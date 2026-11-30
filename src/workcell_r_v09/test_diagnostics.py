"""Behavioral and statistical checks for the v0.9 diagnostics.

The fixtures are development units only. These tests neither generate final
held-out evaluation data nor validate a fitted policy's population performance.
"""
from __future__ import annotations

from dataclasses import replace
import math
import unittest

import numpy as np

from workcell_r_v08 import environment as env
from workcell_r_v08.runtime import evaluate_policy, PolicySpec, Observation
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v09.diagnostics import (
    STAGE_IDS, independent_episode_seeds, make_factor_episode, runtime_config,
    evaluate_fixed_plan, query_diagnostics, actuator_factorial, observation_hash,
)
from workcell_r_v09.certification_v09 import (
    REQUIRED_ASSUMPTIONS, zero_failure_sample_size, paired_completion_test,
    bounded_mean_upper, bounded_mean_test, certify_iut_family,
)


ASSUMPTIONS = {k: True for k in REQUIRED_ASSUMPTIONS}


class FactorGeneratorTests(unittest.TestCase):
    def test_stage_ids_are_disjoint(self):
        batches = [independent_episode_seeds(2801, stage, 20) for stage in STAGE_IDS]
        self.assertEqual(len(np.unique(np.concatenate(batches))), len(batches)*20)
        self.assertTrue(np.array_equal(batches[0], independent_episode_seeds(2801, "development", 20)))
        with self.assertRaises(ValueError):
            independent_episode_seeds(1, "unknown", 2)
        with self.assertRaises(ValueError):
            independent_episode_seeds(1, "development", 1_000_000)

    def test_baseline_matches_frozen_v08_generator(self):
        for domain in ("nominal", "joint_shift"):
            for seed in (280100010001, 280100010002):
                old = env.generate_episode(seed, domain, with_labels=False)
                new = make_factor_episode(seed, domain, "baseline")
                self.assertEqual(old.case, new.case)
                for a, b in ((old.obstacle.positions, new.obstacle.positions),
                             (old.obstacle.velocities, new.obstacle.velocities),
                             (old.post_features, new.post_features),
                             (old.query_starts, new.query_starts)):
                    np.testing.assert_array_equal(a, b)
                for query in range(3):
                    self.assertEqual(observation_hash(old.observations_for_action(query)),
                                     observation_hash(new.observations_for_action(query)))

    def test_sensor_factor_preserves_motion_arrivals_and_declared_bounds(self):
        b = make_factor_episode(280100010003, factor="baseline")
        s = make_factor_episode(280100010003, factor="sensor_only")
        np.testing.assert_array_equal(b.obstacle.positions, s.obstacle.positions)
        bobs, sobs = b.observations_for_action(2), s.observations_for_action(2)
        different = 0
        for x, y in zip(bobs, sobs):
            self.assertEqual((x.capture_id, x.captured_at, x.available_at, x.error_radius, x.quality),
                             (y.capture_id, y.captured_at, y.available_at, y.error_radius, y.quality))
            different += not np.array_equal(x.position, y.position)
        self.assertGreater(different, 90)
        self.assertEqual(s.sensor_diagnostics["diagnostic_noise_multiplier"], 2.)

    def test_motion_factor_preserves_measurement_residuals(self):
        b = make_factor_episode(280100010004, factor="baseline")
        m = make_factor_episode(280100010004, factor="motion_only")
        self.assertEqual(b.case, m.case)
        for x, y in zip(b.observations_for_action(2), m.observations_for_action(2)):
            self.assertEqual((x.captured_at, x.available_at, x.error_radius, x.quality),
                             (y.captured_at, y.available_at, y.error_radius, y.quality))
            np.testing.assert_allclose(x.position-b.obstacle.position(x.captured_at),
                                       y.position-m.obstacle.position(y.captured_at), atol=2e-15, rtol=0)

    def test_speed_and_acceleration_limits_are_separate(self):
        s = make_factor_episode(280100010005, factor="speed_only")
        a = make_factor_episode(280100010005, factor="acceleration_only")
        self.assertEqual(s.motion_diagnostics["generator_speed_limit"], 4.)
        self.assertEqual(s.motion_diagnostics["generator_acceleration_limit"], 8.)
        self.assertEqual(a.motion_diagnostics["generator_speed_limit"], 2.5)
        self.assertEqual(a.motion_diagnostics["generator_acceleration_limit"], 16.)

    def test_latency_factor_changes_only_stream_availability(self):
        b = make_factor_episode(280100010006, factor="baseline")
        l = make_factor_episode(280100010006, factor="latency_only")
        bm = {o.capture_id: o for o in b.observations_for_action(2)}
        lm = {o.capture_id: o for o in l.observations_for_action(2)}
        np.testing.assert_array_equal(b.post_features, l.post_features)
        for cid, x in bm.items():
            y = lm[cid]
            np.testing.assert_array_equal(x.position, y.position)
            self.assertEqual(x.captured_at, y.captured_at)
            expected = x.captured_at+2*(x.available_at-x.captured_at) if "-stream-" in cid else x.available_at
            self.assertAlmostEqual(y.available_at, expected, places=14)

    def test_all_environment_matches_v08_stress_for_joint_base(self):
        old = env.generate_episode(280100010007, "out_of_bounds", with_labels=False)
        new = make_factor_episode(280100010007, "joint_shift", "all_environment")
        np.testing.assert_array_equal(old.obstacle.positions, new.obstacle.positions)
        np.testing.assert_array_equal(old.post_features, new.post_features)
        self.assertEqual(observation_hash(old.observations_for_action(2)), observation_hash(new.observations_for_action(2)))


class PhysicalDiagnosticsTests(unittest.TestCase):
    def test_fixed_plan_matches_v08_compatibility_controller(self):
        for domain in ("nominal", "joint_shift", "out_of_bounds"):
            e = env.generate_episode(280100010008, domain, with_labels=False)
            c = runtime_config(domain)
            for action in (0, 1, 2):
                a = evaluate_policy(e.obstacle, e.observations_for_action(action), e.query_starts[action],
                                    e.dwell, PolicySpec("old", start_guard=True, monitor=True), c)
                b = evaluate_fixed_plan(e.obstacle, e.observations_for_action(action), e.query_starts[action], e.dwell, config=c)
                for key in ("outcome", "started", "aborted", "abort_at", "applied_at", "returned_home_at",
                            "guard_checks", "observations_used", "first_violation"):
                    self.assertEqual(a[key], b[key], key)
                self.assertAlmostEqual(a["minimum_margin"], b["minimum_margin"], places=14)
                np.testing.assert_array_equal(a["robot_trajectory"].positions, b["robot_trajectory"].positions)

    def test_query_content_controls_preserve_physical_results(self):
        for domain in ("nominal", "joint_shift", "out_of_bounds"):
            e = env.generate_episode(280100010009, domain, with_labels=False)
            result = query_diagnostics(e, include_traces=True)
            self.assertEqual(len(result["rows"]), 8)
            self.assertEqual(len(result["matched_content_checks"]), 3)
            for check in result["matched_content_checks"]:
                self.assertTrue(check["same_physical_path"])
                self.assertTrue(check["same_outcome"])
            rows = {r["policy"]: r for r in result["rows"]}
            self.assertEqual(rows["fresh"]["query_cost"], rows["fresh_response_hidden"]["query_cost"])
            for row in result["rows"]:
                for step in row["trace"]:
                    if step["available_at"] is not None:
                        self.assertLessEqual(step["available_at"], step["at"]+1e-12)
                        self.assertLessEqual(step["captured_at"], step["at"]+1e-12)

    def test_actuator_intervention_preserves_nominal_plan_and_sensors(self):
        e = make_factor_episode(280100010010)
        rows = actuator_factorial(e, include_traces=True)
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({r["nominal_plan_sha256"] for r in rows}), 1)
        self.assertEqual(len({r["observation_bank_sha256"] for r in rows}), 1)
        self.assertEqual(len({r["obstacle_path_sha256"] for r in rows}), 1)
        for row in rows:
            if row["declaration_matched_to_actual"]:
                self.assertEqual(row["actual_control_delay_s"], row["declared_control_delay_s"])
                self.assertEqual(row["actual_retreat_amax"], row["declared_retreat_amax"])
            else:
                self.assertEqual(row["declared_control_delay_s"], .04)
                self.assertEqual(row["declared_retreat_amax"], 8.)

    def test_actual_delay_is_applied_and_retreat_is_scored(self):
        obstacle = PiecewiseTrajectory.stationary(-2.5, 5., [1.2, 0., 0.])
        observations = tuple(Observation(f"obs{i}", float(t), float(t), [1.2, 0., 0.], .08)
                             for i, t in enumerate(np.linspace(0., 5., 101)))
        c = runtime_config(actual_control_delay_s=.1, actual_retreat_amax=4.)
        result = evaluate_fixed_plan(obstacle, observations, .1, .5, config=c)
        self.assertTrue(result["aborted"])
        self.assertAlmostEqual(result["applied_at"]-result["abort_at"], .1)
        self.assertGreater(result["returned_home_at"], result["applied_at"])
        path = result["robot_trajectory"]
        self.assertEqual(path.knots[-1], 5.)
        after = path.knots[:-1] >= result["applied_at"]-1e-12
        self.assertLessEqual(float(np.max(np.linalg.norm(path.accelerations[after], axis=1))), 4.+1e-10)
        np.testing.assert_allclose(path.position(5.), [0., 0., .9], atol=1e-12)

    def test_missing_valid_initial_packet_does_not_grant_start(self):
        obstacle = PiecewiseTrajectory.stationary(-2.5, 5., [2., 0., 0.])
        future = Observation("not-arrived", 0., 1., [2., 0., 0.])
        result = evaluate_fixed_plan(obstacle, [future], .1, .5)
        self.assertFalse(result["started"])
        self.assertEqual(result["outcome"], "deferred")


class CertificationTests(unittest.TestCase):
    def _cert(self, n=200, p=1, **kwargs):
        executed = np.ones((n, p), bool)
        failed = np.zeros((n, p), bool)
        return certify_iut_family(executed, failed, {"all": np.ones(n, bool)},
                                  [f"p{j}" for j in range(p)], np.arange(n),
                                  assumptions=ASSUMPTIONS, **kwargs)

    def test_zero_failure_sample_requirements(self):
        self.assertEqual(zero_failure_sample_size(.05, .01/120), 184)
        self.assertEqual(zero_failure_sample_size(.05, .01/8), 131)
        self.assertEqual(zero_failure_sample_size(.05, .01), 90)

    def test_overlapping_groups_do_not_consume_iut_level(self):
        n, p = 140, 8
        report = certify_iut_family(np.ones((n, p), bool), np.zeros((n, p), bool),
                                    {f"g{i}": np.ones(n, bool) for i in range(15)},
                                    [f"p{i}" for i in range(p)], np.arange(n), assumptions=ASSUMPTIONS)
        self.assertEqual(report["policy_test_level"], .01/8)
        self.assertEqual(len(report["certified_policy_names"]), 8)
        self.assertEqual(report["zero_failure_execution_requirement"], 131)

    def test_zero_execution_group_is_uncertified(self):
        ex = np.ones((200, 1), bool)
        ex[:50] = False
        report = certify_iut_family(ex, np.zeros_like(ex), {"unsupported": np.arange(200)<50},
                                    ["p"], np.arange(200), assumptions=ASSUMPTIONS)
        self.assertEqual(report["certified_policy_names"], [])
        group = report["policies"][0]["groups"][0]
        self.assertEqual(group["p_value"], 1.)
        self.assertEqual(group["risk_upper_at_policy_level"], 1.)

    def test_missing_sampling_assumption_rejects(self):
        report = certify_iut_family(np.ones((200, 1)), np.zeros((200, 1)),
                                    {"all": np.ones(200)}, ["p"], np.arange(200))
        self.assertFalse(report["assumptions_satisfied"])
        self.assertEqual(report["certified_policy_names"], [])

    def test_duplicate_parent_ids_reject(self):
        report = certify_iut_family(np.ones((200, 1)), np.zeros((200, 1)),
                                    {"all": np.ones(200)}, ["p"], np.zeros(200), assumptions=ASSUMPTIONS)
        self.assertFalse(report["unique_independent_unit_ids"])
        self.assertEqual(report["certified_policy_names"], [])

    def test_paired_completion_exact_tail(self):
        result = paired_completion_test(np.r_[np.ones(8), np.zeros(2)], np.zeros(10))
        self.assertEqual(result["wins"], 8)
        self.assertEqual(result["ties"], 2)
        self.assertAlmostEqual(result["p_value"], 1/256)
        self.assertEqual(paired_completion_test(np.ones(8), np.ones(8))["p_value"], 1.)

    def test_empirical_bernstein_matches_formula(self):
        x = np.linspace(.1, .5, 100)
        expected = x.mean()+math.sqrt(2*x.var(ddof=1)*math.log(40)/100)+7*math.log(40)/(3*99)
        self.assertAlmostEqual(bounded_mean_upper(x, (0., 1.), .05), expected)

    def test_cost_bound_uses_declared_support_and_handles_small_n(self):
        with self.assertRaises(ValueError):
            bounded_mean_upper([.2, 2.1], (0., 2.))
        self.assertEqual(bounded_mean_upper([.2], (0., 2.)), 2.)
        self.assertEqual(bounded_mean_test([.2], (0., 2.), 1.)["p_value"], 1.)

    def test_bernstein_pvalue_inverts_upper_bound(self):
        x = np.full(1000, .2)
        result = bounded_mean_test(x, (0., 2.), 1., .01)
        self.assertTrue(result["passes_at_policy_level"])
        self.assertLess(result["p_value"], .01)
        poorer = bounded_mean_test(np.full(1000, .99), (0., 2.), 1., .01)
        self.assertFalse(poorer["passes_at_policy_level"])
        self.assertGreater(poorer["p_value"], .01)

    def test_joint_release_can_pass_all_components(self):
        n = 1000
        completed = np.zeros((n, 1), bool)
        completed[:800] = True
        reference = np.zeros(n, bool)
        reference[:200] = True
        report = self._cert(n=n, completed=completed, comparator_completed=reference,
                            losses=np.full((n, 1), .2), comparator_losses=np.full(n, .6),
                            loss_bounds=(0., 2.), comparator_name="frozen_ref")
        self.assertEqual(report["certified_policy_names"], ["p0"])
        self.assertEqual(report["claim_type"], "risk_completion_cost")

    def test_tied_completion_blocks_release_despite_risk_and_cost(self):
        n = 1000
        report = self._cert(n=n, completed=np.ones((n, 1)), comparator_completed=np.ones(n),
                            losses=np.full((n, 1), .2), loss_bounds=(0., 2.))
        self.assertEqual(report["risk_certified_policy_names"], ["p0"])
        self.assertEqual(report["certified_policy_names"], [])

    def test_unstarted_failure_prevents_acceptance(self):
        ex, bad = np.ones((200, 1), bool), np.zeros((200, 1), bool)
        ex[0] = False
        bad[0] = True
        report = certify_iut_family(ex, bad, {"all": np.ones(200)}, ["p"], np.arange(200), assumptions=ASSUMPTIONS)
        self.assertEqual(report["certified_policy_names"], [])
        self.assertEqual(report["policies"][0]["n_failed_without_execution"], 1)

    def test_incoherent_completion_and_missing_cost_support_reject(self):
        with self.assertRaises(ValueError):
            certify_iut_family(np.zeros((200, 1)), np.zeros((200, 1)), {"all": np.ones(200)},
                               ["p"], np.arange(200), completed=np.ones((200, 1)),
                               comparator_completed=np.zeros(200), assumptions=ASSUMPTIONS)
        with self.assertRaises(ValueError):
            self._cert(losses=np.zeros((200, 1)))


if __name__ == "__main__":
    unittest.main()
