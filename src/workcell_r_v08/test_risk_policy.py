"""Tests for statistical denominators, censoring, and split boundaries."""
from __future__ import annotations

import unittest

import numpy as np
from scipy.stats import binom

from certification import (REQUIRED_ASSUMPTIONS, binomial_upper,
                           certify_policy_family, choose_certified_policy)
from risk_policy import (ConstantProbability, HazardBundle, fit_hazard,
                         fit_query_values, fit_risk, first_hit_quantile,
                         hazard_training_rows, predict_cdf, predict_query_values,
                         predict_risk, suggest_monitor_interval)


ASSUMPTIONS = {k: True for k in REQUIRED_ASSUMPTIONS}


class ExactRiskValidationTests(unittest.TestCase):
    def certify(self, ex, bad, groups=None, names=None, ids=None, **kwargs):
        n, p = ex.shape
        return certify_policy_family(
            ex, bad, groups or {"all": np.ones(n, dtype=bool)},
            names or [f"p{j}" for j in range(p)],
            list(range(n)) if ids is None else ids,
            assumptions=ASSUMPTIONS, **kwargs)

    def test_zero_failure_sample_requirement(self):
        self.assertGreater(binomial_upper(0, 58), 0.05)
        self.assertLess(binomial_upper(0, 59), 0.05)
        self.assertGreater(binomial_upper(0, 298), 0.01)
        self.assertLess(binomial_upper(0, 299), 0.01)

    def test_exact_upper_inverts_binomial_tail(self):
        for k, n in [(1, 20), (5, 100), (22, 30)]:
            upper = binomial_upper(k, n, 0.003)
            self.assertAlmostEqual(float(binom.cdf(k, n, upper)), 0.003, places=11)

    def test_execution_denominator_not_all_requests(self):
        ex = np.zeros((1000, 1), dtype=bool)
        ex[:40] = True
        bad = np.zeros_like(ex)
        bad[:20] = True
        report = self.certify(ex, bad)
        group = report["policies"][0]["groups"][0]
        self.assertEqual(group["n_executed"], 40)
        self.assertEqual(group["empirical_conditional_risk"], 0.5)
        self.assertFalse(report["certified_policy_names"])

    def test_latent_stress_group_can_block_average_pass(self):
        ex = np.ones((10000, 1), dtype=bool)
        bad = np.zeros_like(ex)
        bad[:20] = True
        stress = np.arange(10000) < 40
        report = self.certify(ex, bad, groups={"all": np.ones(10000, bool), "stress": stress})
        groups = report["policies"][0]["groups"]
        self.assertTrue(groups[0]["bound_pass"])
        self.assertFalse(groups[1]["bound_pass"])
        self.assertFalse(report["certified_policy_names"])

    def test_multiplicity_and_zero_execution_are_not_ignored(self):
        ex = np.ones((60, 2), dtype=bool)
        bad = np.zeros_like(ex)
        one = self.certify(ex[:, :1], bad[:, :1])
        two = self.certify(ex, bad)
        self.assertEqual(one["certified_policy_names"], ["p0"])
        self.assertEqual(two["registered_comparisons"], 2)
        self.assertFalse(two["certified_policy_names"])
        empty = self.certify(np.zeros((60, 1), bool), bad[:, :1])
        self.assertIsNone(empty["policies"][0]["groups"][0]["empirical_conditional_risk"])
        self.assertFalse(empty["certified_policy_names"])

    def test_repeated_world_id_withholds_certification(self):
        ex = np.ones((1000, 1), dtype=bool)
        report = self.certify(ex, np.zeros_like(ex), ids=np.arange(1000) // 10)
        self.assertTrue(report["policies"][0]["all_group_bounds_pass"])
        self.assertFalse(report["unique_independent_unit_ids"])
        self.assertFalse(report["certified_policy_names"])

    def test_unaffirmed_sampling_assumptions_withhold_certification(self):
        ex = np.ones((1000, 1), dtype=bool)
        report = certify_policy_family(ex, np.zeros_like(ex), {"all": ex[:, 0]}, ["a"], range(1000))
        self.assertTrue(report["policies"][0]["all_group_bounds_pass"])
        self.assertFalse(report["assumptions_satisfied"])
        self.assertIsNone(choose_certified_policy(report, {"a": 1.0}))

    def test_no_unauthorized_best_effort_fallback(self):
        report = {"certified_policy_names": ["safe_a", "safe_b"]}
        chosen = choose_certified_policy(report, {"safe_a": 0.2, "safe_b": 0.3, "unsafe": 1.0})
        self.assertEqual(chosen, "safe_b")
        self.assertIsNone(choose_certified_policy({"certified_policy_names": []}, {"unsafe": 1.0}))

    def test_failure_without_start_remains_visible(self):
        ex = np.zeros((100, 1), bool)
        bad = ex.copy()
        bad[0, 0] = True
        report = self.certify(ex, bad)
        self.assertEqual(report["policies"][0]["n_failed_without_execution"], 1)
        self.assertFalse(report["certified_policy_names"])


class HazardCensoringTests(unittest.TestCase):
    def test_partial_censoring_and_first_event_boundary(self):
        x = np.arange(5, dtype=float)[:, None]
        hit = np.array([0.0, 0.5, np.inf, 1.5, 1.0])
        censor = np.array([2.0, 2.0, 0.75, 0.75, 2.0])
        rows, y, parent, bins = hazard_training_rows(x, hit, censor, [0, 0.5, 1, 2])
        observed = {(int(p), int(b)): bool(z) for p, b, z in zip(parent, bins, y)}
        self.assertEqual(observed, {(0, 0): True, (1, 0): True, (2, 0): False,
                                    (3, 0): False, (4, 0): False, (4, 1): True})
        self.assertEqual(len(rows), 6)

    def test_conditional_hazard_product_not_independent_marginals(self):
        bundle = HazardBundle(ConstantProbability(0.2), np.array([0., 1., 2., 3.]), 1)
        cdf = predict_cdf(bundle, np.array([[0.], [1.]]))
        np.testing.assert_allclose(cdf[0], [0.2, 0.36, 0.488])
        self.assertTrue(np.all(np.diff(cdf, axis=1) >= 0))
        np.testing.assert_array_equal(first_hit_quantile(bundle, [[0.]], .3, side="left"), [1.])
        np.testing.assert_array_equal(first_hit_quantile(bundle, [[0.]], .3, side="right"), [2.])
        self.assertTrue(np.isinf(first_hit_quantile(bundle, [[0.]], .8)[0]))

    def test_cadence_respects_declared_runtime_caps(self):
        bundle = HazardBundle(ConstantProbability(0.8), np.array([0., .1, .2]), 1)
        value = suggest_monitor_interval(bundle, [[0.]], q=.05, reaction_allowance=.1,
                                         min_interval=.02, max_interval=.2)
        np.testing.assert_array_equal(value, [.02])

    def test_all_censored_training_is_valid_and_non_destructive(self):
        x = np.arange(10, dtype=float)[:, None]
        snapshot = x.copy()
        m = fit_hazard(x, np.full(10, np.inf), np.full(10, 2.), [0, .5, 1., 2.])
        np.testing.assert_array_equal(predict_cdf(m, x), np.zeros((10, 3)))
        np.testing.assert_array_equal(x, snapshot)
        self.assertEqual(m.metadata["observed_events_in_bins"], 0)


class RiskTrainingBoundaryTests(unittest.TestCase):
    def test_overlapping_parent_splits_rejected(self):
        x = np.ones((5, 2, 3))
        y = np.zeros((5, 2), bool)
        with self.assertRaisesRegex(ValueError, "overlap"):
            fit_risk(x, y, x, y, train_ids=range(5), calibration_ids=range(5))

    def test_phase_calibration_and_inputs_preserved(self):
        tx = np.ones((10, 2, 3))
        ty = np.zeros((10, 2), bool)
        cy = ty.copy()
        cy[:3, 0] = True
        cy[:8, 1] = True
        snapshot = tx.copy()
        model = fit_risk(tx, ty, tx, cy, train_ids=range(10), calibration_ids=range(10, 20))
        prediction = predict_risk(model, tx)
        np.testing.assert_allclose(prediction, np.tile([.3, .8], (10, 1)))
        np.testing.assert_array_equal(tx, snapshot)
        self.assertTrue(model.metadata["parent_disjointness_checked"])

    def test_critic_uses_pre_query_feature_dimension(self):
        x = np.arange(30, dtype=float)[:, None]
        costs = np.column_stack((np.ones(30), np.full(30, .5)))
        m = fit_query_values(x, costs, config={"max_iter": 3, "min_samples_leaf": 5})
        p = predict_query_values(m, x)
        np.testing.assert_allclose(p, costs)
        with self.assertRaises(ValueError):
            predict_query_values(m, np.column_stack((x, x)))


if __name__ == "__main__":
    unittest.main()
