import tempfile
import unittest
from pathlib import Path
import joblib
import numpy as np

from workcell_r_v11.selection import (OUTCOMES, METHODS, TERMINAL_LOSS,
    fit_paired_selectors, freeze_paired_selection, calibrate_paired_cost,
    paired_coverage_report)


class PairedSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(781)
        cls.x = rng.normal(size=(60, 4))
        cls.o = np.asarray(OUTCOMES)[rng.integers(0, 4, (60, 3))]
        cls.ob = rng.integers(0, 30, (60, 3)); cls.g = rng.integers(1, 15, (60, 3))
        cls.cost = np.stack([cls.o == s for s in OUTCOMES], axis=2) @ TERMINAL_LOSS + .005*cls.ob + .001*cls.g

    def model(self):
        return fit_paired_selectors(self.x, self.o, self.ob, self.g,
            ('baseline', 'arm1', 'arm2'), 'baseline', 10, np.arange(60))

    def test_algebraic_consistency_and_baseline(self):
        m = self.model(); p = m.estimates(self.x[:7])
        np.testing.assert_allclose(p['probabilities'].sum(axis=2), 1.)
        self.assertTrue((p['probabilities'] >= 0).all())
        np.testing.assert_allclose(p['cost'], p['probabilities'] @ TERMINAL_LOSS + .005*p['observations'] + .001*p['guards'])
        np.testing.assert_array_equal(p['paired_loss'][:, 0], 0.)
        np.testing.assert_array_equal(p['paired_completion'][:, 0], 0.)
        np.testing.assert_array_equal(p['cost'][:, -1], 1.)
        for method in METHODS:
            q = m.predict(self.x[:7], method, dict(completion_tolerance=0., minimum_cost_gain=0., completion_weight=0., baseline_only=True))
            np.testing.assert_array_equal(q['action'], 0)

    def test_freeze_calibration_disjointness_roundtrip(self):
        m = self.model()
        with self.assertRaises(ValueError):
            freeze_paired_selection(m, self.x, self.cost, self.o == 'completed', np.arange(60))
        freeze_paired_selection(m, self.x, self.cost, self.o == 'completed', np.arange(60, 120))
        before = {k:m.policy_fingerprint(k) for k in METHODS}
        with self.assertRaises(ValueError):
            calibrate_paired_cost(m, self.x, self.cost, np.arange(60, 120))
        for method in METHODS:
            calibrate_paired_cost(m, self.x, self.cost, np.arange(120, 180), method)
            self.assertEqual(before[method], m.policy_fingerprint(method))
        with self.assertRaises(ValueError):
            freeze_paired_selection(m, self.x, self.cost, self.o == 'completed', np.arange(180, 240))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'model.joblib'; joblib.dump(m, p); restored = joblib.load(p)
            for method in METHODS:
                self.assertEqual(before[method], restored.policy_fingerprint(method))
                np.testing.assert_array_equal(m.predict(self.x, method)['action'], restored.predict(self.x, method)['action'])
        self.assertEqual(paired_coverage_report(m, self.x, self.cost)['n_parents'], 60)

    def test_duplicate_parents_and_invalid_counts(self):
        with self.assertRaises(ValueError):
            fit_paired_selectors(self.x, self.o, self.ob, self.g,
                ('baseline', 'a', 'b'), 'baseline', 0, [1]*60)
        bad = self.ob.astype(float); bad[0, 0] = 105
        with self.assertRaises(ValueError):
            fit_paired_selectors(self.x, self.o, bad, self.g,
                ('baseline', 'a', 'b'), 'baseline', 0, np.arange(60))


if __name__ == '__main__':
    unittest.main()
