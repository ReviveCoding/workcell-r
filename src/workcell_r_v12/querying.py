"""Deadline-aware query utility; no query prediction authorizes movement."""
from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class QueryOffer:
    offer_id: str
    promised_capture_at: float
    promised_available_at: float
    acquisition_cost: float
    changes_content: bool
    includes_cache_revision: bool = False

    def __post_init__(self):
        values = (self.promised_capture_at, self.promised_available_at, self.acquisition_cost)
        if not self.offer_id or not all(math.isfinite(v) for v in values) or self.acquisition_cost < 0 or self.promised_available_at < self.promised_capture_at:
            raise ValueError('Valid timed query offer required')


def query_decision(offer, *, now, latest_capture_at, last_feasible_start,
                   expected_loss_reuse=None, expected_loss_with_query=None,
                   predicted_passive_capture_at=None, minimum_net_gain=0.):
    """Require a causal value estimate, new content, and remaining task time.

    Value estimates must already include the effect of waiting for a response.
    This adapter receives no future measurements, scene truth or test labels.
    Without an upstream value model it defaults to reuse. This is explicit
    missing evidence, not a claim that the query's value is zero.
    """
    vals = (now, latest_capture_at, last_feasible_start, minimum_net_gain)
    if not isinstance(offer, QueryOffer) or not all(math.isfinite(v) for v in vals) or minimum_net_gain < 0:
        raise ValueError('Finite current timing and query offer required')
    result = dict(query=False, offer_id=offer.offer_id, scope='utility_only_guard_still_required',
                  acquisition_cost=offer.acquisition_cost, includes_cache_revision=offer.includes_cache_revision)
    if offer.promised_available_at < now:
        return dict(result, reason='offer_already_expired')
    if offer.promised_available_at > last_feasible_start:
        return dict(result, reason='response_after_last_full_task_start')
    if not offer.changes_content:
        return dict(result, reason='same_content_as_reuse')
    if offer.promised_capture_at <= latest_capture_at and not offer.includes_cache_revision:
        return dict(result, reason='no_new_capture_or_revision')
    if predicted_passive_capture_at is not None:
        if not math.isfinite(predicted_passive_capture_at):
            raise ValueError('Invalid passive stream prediction')
        if predicted_passive_capture_at >= offer.promised_capture_at and not offer.includes_cache_revision:
            return dict(result, reason='passive_content_predicted_at_least_as_fresh')
    if expected_loss_reuse is None or expected_loss_with_query is None:
        return dict(result, reason='no_independent_value_model')
    if not all(math.isfinite(v) and 0 <= v <= 21 for v in (expected_loss_reuse, expected_loss_with_query)):
        raise ValueError('Finite bounded causal loss predictions required')
    gain = expected_loss_reuse - expected_loss_with_query - offer.acquisition_cost
    return dict(result, query=gain > minimum_net_gain,
        reason='positive_predicted_net_gain' if gain > minimum_net_gain else 'insufficient_predicted_net_gain',
        predicted_net_gain=gain, gain_is_observed=False)
