import unittest
from workcell_r_v11.querying import QueryOffer, query_decision


class QueryTests(unittest.TestCase):
    def test_deadline_and_missing_value_model(self):
        q=QueryOffer('fresh', .4, .5, .3, True)
        common=dict(now=.2, latest_capture_at=.1, last_feasible_start=.6)
        self.assertFalse(query_decision(q, **common)['query'])
        self.assertEqual(query_decision(q, **{**common,'last_feasible_start':.49})['reason'], 'response_after_last_full_task_start')
        self.assertTrue(query_decision(q, **common, expected_loss_reuse=1., expected_loss_with_query=.5)['query'])
        self.assertFalse(query_decision(q, **common, expected_loss_reuse=1., expected_loss_with_query=.8)['query'])
        self.assertFalse(query_decision(q, **common, expected_loss_reuse=1., expected_loss_with_query=.1, predicted_passive_capture_at=.45)['query'])

    def test_content_and_revision_are_explicit(self):
        common=dict(now=.2, latest_capture_at=.1, last_feasible_start=.6, expected_loss_reuse=1., expected_loss_with_query=.1)
        self.assertFalse(query_decision(QueryOffer('reuse', .4, .5, 0., False), **common)['query'])
        self.assertFalse(query_decision(QueryOffer('old', .1, .5, 0., True), **common)['query'])
        self.assertTrue(query_decision(QueryOffer('revision', .1, .5, 0., True, True), **common)['query'])


if __name__ == '__main__':
    unittest.main()
