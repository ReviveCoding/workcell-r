import unittest
import numpy as np
from workcell_r_v09.observability import stationary_source,branch_future,common_prefix_audit,passive_processing_pause


class ObservabilityTests(unittest.TestCase):
    def test_shared_observed_prefix_and_different_future(self):
        a=stationary_source(900001000)
        b=branch_future(a)
        self.assertTrue(common_prefix_audit(a,b,.7)['passed'])
        self.assertGreater(np.max(np.abs(a.obstacle.positions-b.obstacle.positions)),.1)
        self.assertEqual(a.seed,b.seed)
        self.assertEqual(a.dwell,b.dwell)

    def test_query_capture_not_refreshed_by_branch(self):
        a=stationary_source(900002000);b=branch_future(a)
        self.assertEqual(a.fresh_observation.captured_at,b.fresh_observation.captured_at)
        self.assertEqual(a.fresh_observation.available_at,b.fresh_observation.available_at)
        self.assertTrue(np.array_equal(a.fresh_observation.position,b.fresh_observation.position))

    def test_processing_pause_keeps_query_and_truth(self):
        a=stationary_source(900003000);b=passive_processing_pause(a)
        self.assertIs(a.obstacle,b.obstacle)
        self.assertIs(a.fresh_observation,b.fresh_observation)
        self.assertLess(len(b.observations),len(a.observations))
        self.assertTrue(all(not ('-stream-' in o.capture_id and 0<=o.captured_at<1) for o in b.observations))


if __name__=='__main__':
    unittest.main()
