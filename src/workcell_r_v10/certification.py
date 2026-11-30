"""Service-constrained release tests with frozen-policy IUT error control.

Risk and bounded costs retain v0.9's finite-sample tests and support. The new
completion target is an explicit floor plus paired noninferiority. These are
research criteria, not a physical robot or industrial safety certification.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import beta, binom

from workcell_r_v08.certification import binomial_upper, REQUIRED_ASSUMPTIONS
from workcell_r_v09.certification_v09 import (
    certify_iut_family, bounded_mean_upper, bounded_mean_test,
    paired_completion_test, zero_failure_sample_size,
)


def binomial_lower(successes, trials, delta=.05):
    if (not isinstance(successes,(int,np.integer)) or not isinstance(trials,(int,np.integer))
            or trials<0 or not 0<=successes<=trials or not 0<delta<1):
        raise ValueError('Invalid binomial counts or level')
    if not trials or not successes:return 0.
    return float(beta.ppf(delta,successes,trials-successes+1))


def _paired(completed, reference):
    a,b=np.asarray(completed),np.asarray(reference)
    if (a.ndim!=1 or not len(a) or a.shape!=b.shape
            or not np.isin(a,(0,1)).all() or not np.isin(b,(0,1)).all()):
        raise ValueError('Nonempty paired binary parent vectors required')
    return a.astype(bool),b.astype(bool)


def completion_floor_test(completed, floor=.05, local_delta=.05):
    a=np.asarray(completed)
    if a.ndim!=1 or not len(a) or not np.isin(a,(0,1)).all() or not 0<floor<1:
        raise ValueError('Invalid binary completion sample or floor')
    n,k=len(a),int(a.sum()); lower=binomial_lower(k,n,local_delta)
    p=float(binom.sf(k-1,n,floor))
    return {'method':'exact one-sided binomial completion floor', 'n_parents':n,
        'completed':k,'completion_rate':float(k/n),'minimum_completion':float(floor),
        'lower_bound_at_policy_level':lower,'policy_test_level':float(local_delta),
        'p_value':p,'passes_at_policy_level':bool(lower>floor and p<=local_delta)}


def paired_noninferiority_test(completed, reference, margin=.01, local_delta=.05):
    """H0: E[C-Cref] <= -margin, on independent paired parents.

    For positive margins, bound loss and win probabilities separately by exact
    binomial intervals at delta/2 each. Their simultaneous event yields the
    valid upper bound U[P(loss)]-L[P(win)] on the mean completion deficit. The
    two within-parent indicators need not be independent. Numerical inversion
    rounds upward. Margin zero uses the exact paired-discordance test.
    """
    a,b=_paired(completed,reference)
    if not np.isfinite(margin) or not 0<=margin<1 or not 0<local_delta<1:
        raise ValueError('Invalid noninferiority margin or level')
    if margin==0:
        out=paired_completion_test(a,b)
        out.update(noninferiority_margin=0.,policy_test_level=float(local_delta),
            passes_at_policy_level=bool(out['p_value']<=local_delta))
        return out
    n=len(a);wins=int((a&~b).sum());losses=int((~a&b).sum())
    def upper(delta):
        if delta<=0:return 1.
        return binomial_upper(losses,n,delta/2)-binomial_lower(wins,n,delta/2)
    bound=upper(local_delta)
    p=1.
    if upper(1.-1e-15)<margin:
        lo,hi=0.,1.-1e-15
        for _ in range(80):
            mid=(lo+hi)/2
            if upper(mid)<margin:hi=mid
            else:lo=mid
        p=float(np.nextafter(hi,1.))
    return {'method':'paired noninferiority via exact binomial loss/win bounds with internal delta/2 allocation',
        'n_parents':n,'wins':wins,'losses':losses,'ties':n-wins-losses,
        'mean_improvement':float(a.mean()-b.mean()),'noninferiority_margin':float(margin),
        'deficit_upper_bound_at_policy_level':float(bound),
        'improvement_lower_bound_at_policy_level':float(-bound),
        'policy_test_level':float(local_delta),'p_value':p,
        'passes_at_policy_level':bool(bound<margin and p<=local_delta)}


def certify_constrained_family(executed, failed, groups, policy_names,
        independent_unit_ids, *, alpha=.05, delta=.01, min_executions=1,
        assumptions=None, completed=None, comparator_completed=None,
        losses=None, comparator_losses=None, loss_bounds=(0.,21.),
        maximum_mean_loss=1., comparator_name=None, completion_margin=.01,
        minimum_completion=.05):
    """All frozen group risks, service floor, paired NI and cost tests must pass.

    The caller allocates delta across registered fits/runs before calling; this
    function allocates across fixed candidates. IUT takes the maximum component
    p-value and does not claim simultaneous numerical coverage of every row.
    Unaffirmed deployment/sampling assumptions prevent acceptance.
    """
    if completed is None or comparator_completed is None:
        raise ValueError('Constrained release requires completion and a paired comparator')
    ex=np.asarray(executed);co=np.asarray(completed);ref=np.asarray(comparator_completed)
    if ex.ndim!=2 or min(ex.shape)<1:
        raise ValueError('Nonempty parent by policy matrices are required')
    if co.shape!=ex.shape or not np.isin(co,(0,1)).all():
        raise ValueError('Completion must match the binary parent by policy matrix')
    if ref.shape==(len(ex),):ref=np.repeat(ref[:,None],ex.shape[1],axis=1)
    if ref.shape!=ex.shape or not np.isin(ref,(0,1)).all():
        raise ValueError('Invalid paired comparator completion')
    bad=np.asarray(failed)
    if np.any(co.astype(bool)&(~ex.astype(bool)|bad.astype(bool))):
        raise ValueError('Completion must imply started and nonfailed')
    report=certify_iut_family(ex,failed,groups,policy_names,independent_unit_ids,
        alpha=alpha,delta=delta,min_executions=min_executions,assumptions=assumptions,
        losses=losses,comparator_losses=comparator_losses,loss_bounds=loss_bounds,
        maximum_mean_loss=maximum_mean_loss,comparator_name=comparator_name)
    local=report['policy_test_level'];report['certified_policy_names']=[]
    report.update(claim_type='risk_service_noninferiority_cost',
        completion_noninferiority_margin=float(completion_margin),
        minimum_completion=float(minimum_completion),
        physical_robot_safety_certification=False,
        declaration_scope='future population and physical/time assumptions are declared applicability conditions, not empirically proved by Boolean flags')
    for j,item in enumerate(report['policies']):
        ni=paired_noninferiority_test(co[:,j],ref[:,j],completion_margin,local)
        floor=completion_floor_test(co[:,j],minimum_completion,local)
        item['utility_results'].update(completion_noninferiority=ni,completion_floor=floor)
        item['component_p_values'].update(completion_noninferiority=ni['p_value'],completion_floor=floor['p_value'])
        item['joint_p_value']=max(item['component_p_values'].values())
        item['utility_criteria_pass']=all(r.get('passes_at_policy_level',r['p_value']<=local)
            for r in item['utility_results'].values())
        passed=bool(item['risk_criteria_pass'] and item['utility_criteria_pass'] and item['joint_p_value']<=local)
        item['certified_under_declared_assumptions']=passed
        if passed:report['certified_policy_names'].append(item['policy'])
    return report


def cost_support_planning_floor(effect_size, support_width=21., local_delta=.05/12):
    """Optimistic arithmetic lower n from EB support term only, not power."""
    if not np.isfinite(effect_size+support_width) or effect_size<=0 or support_width<=0 or not 0<local_delta<1:
        raise ValueError('Positive effect/support and valid level required')
    threshold=1.+7.*support_width*np.log(2./local_delta)/(3.*effect_size)
    n=int(np.floor(threshold)+1)
    return {'minimum_n_support_term_only':n,'assumed_effect_size':float(effect_size),
        'support_width':float(support_width),'policy_test_level':float(local_delta),
        'scope':'zero variance term and fixed population effect assumed; not sufficient sample size or statistical power'}
