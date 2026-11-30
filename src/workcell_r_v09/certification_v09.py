"""Predeclared policy-level intersection-union certification.

Units are independent parent episodes, not frames or policy rows.  Candidates,
groups, loss bounds, comparators and criteria must be fixed before these data.
The risk test is exact conditional binomial.  Completion superiority uses the
exact paired-discordance test.  Bounded mean costs use a finite-sample empirical
Bernstein inequality, not a normal approximation or a five-seed bootstrap.

IUT: the maximum valid component p-value is valid for the null that at least one
required component is false. Bonferroni applies between candidate policies.
This controls erroneous policy acceptance; it does not make every displayed
group-wise numerical confidence bound simultaneously correct.

References:
  Berger and Hsu (1996), Theorem 1, DOI 10.1214/ss/1032280304.
  Angelopoulos et al., Learn then Test, https://arxiv.org/abs/2110.01052.
  Maurer and Pontil (2009), Theorem 4, https://arxiv.org/abs/0907.3740.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Mapping, Sequence

import numpy as np
from scipy.stats import binom

from workcell_r_v08.certification import binomial_upper, REQUIRED_ASSUMPTIONS


def _binary(values, name):
    a = np.asarray(values)
    if not np.isin(a, (0, 1)).all():
        raise ValueError(f"{name} must contain only binary observations")
    return a.astype(bool)


def _matrix(values, shape, name, *, binary=False, broadcast=False):
    a = _binary(values, name) if binary else np.asarray(values, float)
    if broadcast and a.shape == (shape[0],):
        a = np.repeat(a[:, None], shape[1], axis=1)
    if a.shape != shape or (not binary and not np.isfinite(a).all()):
        raise ValueError(f"{name} must have shape {shape} and finite entries")
    return a


def zero_failure_sample_size(alpha=.05, local_delta=.01):
    if not 0 < alpha < 1 or not 0 < local_delta < 1:
        raise ValueError("Risk and test level must be in (0,1)")
    return int(math.ceil(math.log(local_delta) / math.log1p(-alpha)))


def paired_completion_test(completed, comparator_completed):
    """H0: E[C - C_ref] <= 0 for i.i.d. paired Bernoulli episodes.

    Conditional on discordance, the null implies win probability <= 1/2.
    Marginalizing that exact conditional test is valid without independence
    between policies within a parent. A zero-discordance sample has p=1.
    """
    a, b = _binary(completed, "completed"), _binary(comparator_completed, "reference completed")
    if a.ndim != 1 or a.shape != b.shape or len(a) == 0:
        raise ValueError("Completion arrays must be nonempty paired vectors")
    wins = int((a & ~b).sum())
    losses = int((~a & b).sum())
    n = wins + losses
    return {"method": "exact one-sided paired Bernoulli discordance test",
            "n_parents": len(a), "wins": wins, "losses": losses,
            "ties": int(len(a)-n), "mean_improvement": float(a.mean()-b.mean()),
            "p_value": float(binom.sf(wins-1, n, .5)) if n else 1.0}


def bounded_mean_upper(values, bounds, delta=.05):
    """Maurer-Pontil Theorem 4, scaled to an a-priori [lo,hi] support.

    For n>=2: mean + sqrt(2 sample_variance log(2/delta)/n)
    + 7 (hi-lo) log(2/delta)/(3(n-1)). The unbiased sample variance is used.
    A bound inferred from this sample's minimum/maximum is not admissible.
    """
    x = np.asarray(values, float)
    lo, hi = map(float, bounds)
    if (x.ndim != 1 or len(x) < 1 or not np.isfinite(x).all()
            or not math.isfinite(lo+hi) or not lo < hi or not 0 < delta < 1):
        raise ValueError("Invalid bounded sample or confidence level")
    if np.any(x < lo) or np.any(x > hi):
        raise ValueError("Observed cost violates the predeclared support")
    if len(x) < 2:
        return hi
    logterm = math.log(2./delta)
    radius = math.sqrt(2.*float(x.var(ddof=1))*logterm/len(x))
    radius += 7.*(hi-lo)*logterm/(3.*(len(x)-1))
    return float(min(hi, float(x.mean())+radius))


def bounded_mean_test(values, bounds, threshold, local_delta=.05):
    """Conservative one-sided p-value for H0: E[X] >= threshold.

    Invert the same empirical Bernstein upper confidence bound.  The numerical
    p-value is rounded upward and the decision uses strict upper < threshold.
    """
    x = np.asarray(values, float)
    lo, hi = map(float, bounds)
    upper = bounded_mean_upper(x, (lo, hi), local_delta)
    if not math.isfinite(threshold) or not lo <= threshold <= hi:
        raise ValueError("Mean threshold must lie in the predeclared support")
    p = 1.0
    gap = float(threshold-x.mean())
    if len(x) >= 2 and gap > 0:
        a = math.sqrt(2.*float(x.var(ddof=1))/len(x))
        b = 7.*(hi-lo)/(3.*(len(x)-1))
        sqrt_log = 2.*gap/(math.sqrt(a*a+4.*b*gap)+a)
        p = min(1., 2.*math.exp(-sqrt_log*sqrt_log))
        p = float(np.nextafter(p, 1.0))
    return {"method": "finite-sample empirical Bernstein, Maurer-Pontil Theorem 4",
            "n_parents": len(x), "mean": float(x.mean()),
            "sample_variance": float(x.var(ddof=1)) if len(x)>1 else None,
            "predeclared_support": [lo, hi], "null_mean_at_least": float(threshold),
            "upper_bound_at_policy_level": upper,
            "policy_test_level": float(local_delta), "p_value": p,
            "passes_at_policy_level": bool(upper < threshold)}


def certify_iut_family(executed, failed, groups: Mapping[str, np.ndarray],
                       policy_names: Sequence[str], independent_unit_ids,
                       *, alpha=.05, delta=.01, min_executions=1,
                       assumptions: Mapping[str, bool] | None = None,
                       completed=None, comparator_completed=None,
                       losses=None, comparator_losses=None, loss_bounds=None,
                       maximum_mean_loss=1., comparator_name=None):
    """Certify a fixed family under an intersection of registered criteria.

    Optional completion requires a paired comparator. Supplying losses adds
    mean loss < maximum_mean_loss unless that limit is None; supplying
    comparator_losses additionally requires mean paired loss improvement.
    All supplied components must pass.
    Cost support bounds are mandatory when costs are supplied. The caller must
    make them valid for every possible episode, including the declared cap on
    queries, monitor checks, retries and computation charges.
    """
    ex, bad = _binary(executed, "executed"), _binary(failed, "failed")
    if ex.ndim != 2 or bad.shape != ex.shape or min(ex.shape) < 1:
        raise ValueError("executed and failed require equal nonempty [N,P] matrices")
    names = list(map(str, policy_names))
    if len(names) != ex.shape[1] or len(set(names)) != len(names) or any(not x for x in names):
        raise ValueError("Unique named candidates must match policy columns")
    if not groups or any(not isinstance(k, str) or not k for k in groups):
        raise ValueError("Predeclared named groups are required")
    masks = {k: _binary(v, f"group {k}") for k, v in groups.items()}
    if any(v.shape != (len(ex),) for v in masks.values()):
        raise ValueError("Group masks must have length N")
    if (not 0 < alpha < 1 or not 0 < delta < 1
            or min_executions < 1 or int(min_executions) != min_executions):
        raise ValueError("Invalid risk, family error or execution count")
    ids = None if independent_unit_ids is None else list(map(str, independent_unit_ids))
    if ids is not None and len(ids) != len(ex):
        raise ValueError("Independent parent IDs must have length N")
    unique = ids is not None and len(set(ids)) == len(ids)
    declared = {k: (assumptions or {}).get(k) is True for k in REQUIRED_ASSUMPTIONS}
    satisfied = unique and all(declared.values())
    if (completed is None) != (comparator_completed is None):
        raise ValueError("Completion criterion requires candidate and paired comparator")
    complete = None if completed is None else _matrix(completed, ex.shape, "completed", binary=True)
    ref_complete = None if completed is None else _matrix(comparator_completed, ex.shape, "comparator completed", binary=True, broadcast=True)
    if complete is not None and (np.any(complete & ~ex) or np.any(complete & bad)):
        raise ValueError("Completion cannot occur without execution or with failure")
    if comparator_losses is not None and losses is None:
        raise ValueError("Comparator cost requires candidate costs")
    cost = None if losses is None else _matrix(losses, ex.shape, "losses")
    ref_cost = None if comparator_losses is None else _matrix(comparator_losses, ex.shape, "comparator losses", broadcast=True)
    if cost is not None:
        if loss_bounds is None:
            raise ValueError("Cost criteria require a predeclared loss support")
        if maximum_mean_loss is None and ref_cost is None:
            raise ValueError("Cost data require a registered limit or paired comparator")
        lo, hi = map(float, loss_bounds)
        # Validate supports even if no policy is likely to pass risk.
        bounded_mean_upper(cost[:, 0], (lo, hi), delta)
        if np.any(cost < lo) or np.any(cost > hi) or (ref_cost is not None and (np.any(ref_cost < lo) or np.any(ref_cost > hi))):
            raise ValueError("Cost outside predeclared bounds")
    local = float(delta/len(names))
    report = {
        "method": "policy-level intersection-union + Bonferroni across frozen candidates",
        "claim_type": "risk_completion_cost" if complete is not None and cost is not None else "specified_components_only",
        "target_conditional_risk": float(alpha), "family_error_probability": float(delta),
        "candidate_count": len(names), "policy_test_level": local,
        "group_count": len(masks), "minimum_executions": int(min_executions),
        "zero_failure_execution_requirement": zero_failure_sample_size(alpha, local),
        "parent_episodes": len(ex), "unique_independent_unit_ids": unique,
        "assumptions": declared, "assumptions_satisfied": satisfied,
        "unit_id_sha256": hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest() if ids is not None else None,
        "comparator_name": comparator_name,
        "numerical_bound_scope": "each bound individually at policy_test_level; not simultaneous numerical coverage over every group",
        "does_not_cover": ["arbitrary distribution shift", "individual action guarantee", "uncertified physical assumptions", "correlated units relabeled independent", "different fitted models pooled as one policy"],
        "policies": [], "risk_certified_policy_names": [], "certified_policy_names": [],
    }
    for j, name in enumerate(names):
        group_results = []
        for group, mask in masks.items():
            selected = mask & ex[:, j]
            n, k = int(selected.sum()), int((selected & bad[:, j]).sum())
            p = float(binom.cdf(k, n, alpha)) if n else 1.
            upper = binomial_upper(k, n, local)
            enough = n >= min_executions
            group_results.append({"group": group, "n_parents": int(mask.sum()),
                                  "n_executed": n, "n_failed_executed": k,
                                  "empirical_conditional_risk": k/n if n else None,
                                  "risk_upper_at_policy_level": upper,
                                  "p_value": p, "enough_executions": enough,
                                  "pass": bool(enough and p <= local and upper <= alpha)})
        components = {"risk_all_groups": max(g["p_value"] if g["enough_executions"] else 1. for g in group_results)}
        utility_results = {}
        if complete is not None:
            result = paired_completion_test(complete[:, j], ref_complete[:, j])
            components["completion_superiority"] = result["p_value"]
            utility_results["completion_superiority"] = result
        if cost is not None:
            if maximum_mean_loss is not None:
                result = bounded_mean_test(cost[:, j], (lo, hi), maximum_mean_loss, local)
                components["mean_cost_below_limit"] = result["p_value"]
                utility_results["mean_cost_below_limit"] = result
            if ref_cost is not None:
                result = bounded_mean_test(cost[:, j]-ref_cost[:, j], (lo-hi, hi-lo), 0., local)
                components["paired_cost_superiority"] = result["p_value"]
                utility_results["paired_cost_superiority"] = result
        unstarted_failures = int((bad[:, j] & ~ex[:, j]).sum())
        # A conservative observed-data rejection guard, not a new population claim.
        if unstarted_failures:
            components["observed_unstarted_failure_guard"] = 1.
        joint_p = max(components.values())
        risk_pass = bool(satisfied and all(g["pass"] for g in group_results) and not unstarted_failures)
        utility_pass = all(result.get("passes_at_policy_level", result["p_value"] <= local) for result in utility_results.values())
        passed = bool(risk_pass and utility_pass and joint_p <= local)
        item = {"policy": name, "groups": group_results, "component_p_values": components,
                "joint_p_value": joint_p, "risk_criteria_pass": risk_pass,
                "utility_criteria_pass": bool(utility_pass),
                "utility_results": utility_results, "n_failed_without_execution": unstarted_failures,
                "certified_under_declared_assumptions": passed}
        report["policies"].append(item)
        if risk_pass:
            report["risk_certified_policy_names"].append(name)
        if passed:
            report["certified_policy_names"].append(name)
    return report
