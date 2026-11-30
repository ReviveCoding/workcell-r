"""Finite-family selected-risk validation with exact binomial upper bounds.

Reference: Learn then Test, section 3.2, https://arxiv.org/pdf/2110.01052 .
For a policy frozen independently of these outcomes, selected i.i.d. episodes
have a Bernoulli conditional failure probability.  We use one-sided exact
Clopper-Pearson bounds and a Bonferroni allocation across every registered
policy/group comparison.  Groups can overlap and can be offline scenario labels;
they must be fixed independently of certification outcomes.

These are population-level conditional-risk statements under the explicitly
declared assumptions.  They are not guarantees for individual actions, unseen
distribution shifts, or correlated episodes merely given different identifiers.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Mapping, Sequence

import numpy as np
from scipy.stats import beta, binom


REQUIRED_ASSUMPTIONS = (
    "policies_frozen_before_certification",
    "groups_frozen_before_certification",
    "calibration_units_independent",
    "future_population_matches_certification",
)


def binomial_upper(failures: int, trials: int, delta: float = 0.05) -> float:
    """Exact one-sided (1-delta) bound; no executions yields the vacuous 1."""
    if not isinstance(failures, (int, np.integer)) or not isinstance(trials, (int, np.integer)):
        raise ValueError("Binomial counts must be integers")
    if trials < 0 or not 0 <= failures <= trials or not 0 < delta < 1:
        raise ValueError("Invalid binomial counts or tail probability")
    if trials == 0 or failures == trials:
        return 1.0
    if failures == 0:
        return float(-math.expm1(math.log(delta) / trials))
    return float(beta.ppf(1.0-delta, failures+1, trials-failures))


def _bool_array(x, name):
    a = np.asarray(x)
    if not np.isin(a, (0, 1)).all():
        raise ValueError(f"{name} must be binary")
    return a.astype(bool)


def certify_policy_family(executed, failed, groups: Mapping[str, np.ndarray],
                          policy_names: Sequence[str], independent_unit_ids,
                          *, alpha=0.05, delta=0.05, min_executions=30,
                          assumptions: Mapping[str, bool] | None = None) -> dict:
    """Audit [independent parent episodes, fixed policy candidates].

    ``failed`` must describe realized outcomes.  A physical failure without a
    task start is reported separately and is NOT silently put in the selected
    denominator.  No certificate is claimed if assumptions are not affirmed or
    independent-unit IDs repeat.  Unique IDs alone are not evidence of i.i.d.
    sampling; that design remains the caller's responsibility.
    """
    ex, bad = _bool_array(executed, "executed"), _bool_array(failed, "failed")
    if ex.ndim != 2 or bad.shape != ex.shape or min(ex.shape) < 1:
        raise ValueError("executed/failed require the same nonempty [N,P] shape")
    names = list(map(str, policy_names))
    if len(names) != ex.shape[1] or len(set(names)) != len(names) or any(not n for n in names):
        raise ValueError("Unique nonempty policy names must match policy columns")
    if not groups or any(not isinstance(k, str) or not k for k in groups):
        raise ValueError("At least one named predeclared group is required")
    masks = {k: _bool_array(v, f"group {k}") for k, v in groups.items()}
    if any(v.shape != (ex.shape[0],) for v in masks.values()):
        raise ValueError("Each group mask must have length N")
    if not 0 < alpha < 1 or not 0 < delta < 1 or int(min_executions) != min_executions or min_executions < 1:
        raise ValueError("Invalid risk/confidence/sample settings")
    ids = None if independent_unit_ids is None else list(map(str, independent_unit_ids))
    if ids is not None and len(ids) != len(ex):
        raise ValueError("Independent unit IDs must have length N")
    unique_ids = ids is not None and len(set(ids)) == len(ex)
    declared = {k: (assumptions or {}).get(k) is True for k in REQUIRED_ASSUMPTIONS}
    satisfied = all(declared.values()) and unique_ids
    comparisons = len(names) * len(masks)
    local_delta = float(delta / comparisons)
    report = {
        "method": "exact one-sided Clopper-Pearson + Bonferroni fixed-family selected-risk audit",
        "reference": "https://arxiv.org/pdf/2110.01052, section 3.2",
        "target_conditional_risk": float(alpha), "family_error_probability": float(delta),
        "registered_comparisons": comparisons, "per_comparison_delta": local_delta,
        "minimum_selected_executions": int(min_executions), "parent_episodes": len(ex),
        "assumptions": declared, "unique_independent_unit_ids": unique_ids,
        "assumptions_satisfied": satisfied,
        "unit_id_sha256": hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest() if ids is not None else None,
        "scope": "selected population risk within registered groups, conditional on declared sampling assumptions",
        "does_not_cover": ["individual-action guarantee", "arbitrary unseen shift", "uncertified physical bounds", "unreported correlated sampling"],
        "policies": [], "certified_policy_names": [],
    }
    for j, name in enumerate(names):
        group_results = []
        for group_name, mask in masks.items():
            selected = mask & ex[:, j]
            n = int(selected.sum())
            k = int((selected & bad[:, j]).sum())
            upper = binomial_upper(k, n, local_delta)
            p_value = float(binom.cdf(k, n, alpha)) if n else 1.0
            enough = n >= min_executions
            passed = enough and upper <= alpha
            group_results.append({
                "group": group_name, "n_parents": int(mask.sum()), "n_executed": n,
                "n_failed_executed": k,
                "empirical_conditional_risk": k/n if n else None,
                "risk_upper_bound": upper, "exact_lower_tail_p_value": p_value,
                "enough_executions": enough, "bound_pass": bool(passed),
                "n_failed_without_execution": int((mask & ~ex[:, j] & bad[:, j]).sum()),
            })
        all_bounds = all(g["bound_pass"] for g in group_results)
        certified = bool(satisfied and all_bounds)
        report["policies"].append({
            "policy": name, "all_group_bounds_pass": all_bounds,
            "certified_under_declared_assumptions": certified,
            "n_failed_without_execution": int((~ex[:, j] & bad[:, j]).sum()),
            "groups": group_results,
        })
        if certified:
            report["certified_policy_names"].append(name)
    return report


def choose_certified_policy(report: dict, utility: Mapping[str, float]) -> str | None:
    """Choose within the simultaneously accepted family, never an uncertified fallback.

    Utility can be completion rate minus costs.  Ties preserve registered order.
    A no-candidate result is explicit and must not be replaced by 'best effort'.
    """
    names = report.get("certified_policy_names", [])
    if not names:
        return None
    if any(n not in utility or not math.isfinite(float(utility[n])) for n in names):
        raise ValueError("Finite utility is required for every certified candidate")
    return max(names, key=lambda n: utility[n])
