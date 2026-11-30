"""Finite dual lower bounds for the unchanged intersection of balls and slab.

The computed primal point is never used as a distance lower bound.  Every
reported improvement is evaluated from nonnegative Lagrange multipliers.  A
separate strict feasible witness prevents an empty intersection from creating
new permissions. Proven empty sets reject; unverified feasibility retains the
old bound and receives no dual improvement.
"""
from __future__ import annotations

import numpy as np
from functools import lru_cache


def _arrays(points, centers, radii, slab):
    p = np.atleast_2d(np.asarray(points, dtype=float))
    c = np.asarray(centers, dtype=float)
    r = np.asarray(radii, dtype=float)
    if c.ndim == 2:
        c = c[:, None, :]
    if r.ndim == 1:
        r = r[:, None]
    if (p.ndim != 2 or p.shape[1] != 3 or c.ndim != 3
            or c.shape[2] != 3 or c.shape[:2] != r.shape
            or c.shape[1] != len(p) or not len(c)
            or not np.isfinite(p).all() or not np.isfinite(c).all()
            or not np.isfinite(r).all() or np.any(r < 0)
            or not np.isfinite(slab) or slab < 0
            or max(np.max(np.abs(p)),np.max(np.abs(c)),np.max(r),abs(slab))>1e100):
        raise ValueError('Finite points, covering balls, and nonnegative slab required')
    return p, c, r


def independent_ball_lower(points, centers, radii, slab):
    """The preserved v10 lower bound on exactly the same declared support."""
    p, c, r = _arrays(points, centers, radii, slab)
    ball = np.linalg.norm(p[None, :, :] - c, axis=-1) - r
    radial = np.maximum(0., np.linalg.norm(p[None, :, :2] - c[:, :, :2], axis=-1) - r)
    vertical = np.maximum(0., np.abs(p[:, 2]) - slab)
    return np.maximum(ball, np.hypot(radial, vertical[None, :])).max(axis=0)


def feasible_witness(centers, radii, slab, *, sweeps=12):
    """Find, then check, a point strictly inside every covering constraint.

    Cyclic projections are only a search procedure.  Acceptance uses a fresh
    long-double constraint calculation with a conservative arithmetic margin.
    A false return means unverified feasibility, including very thin sets.
    It is not an infeasibility certificate.
    """
    c = np.asarray(centers, dtype=float)
    r = np.asarray(radii, dtype=float)
    n = c.shape[1]
    scale = 1. + np.max(np.abs(c), axis=(0, 2)) + np.max(r, axis=0) + abs(slab)
    tol = 256. * np.finfo(float).eps * scale
    ix = np.argmin(r, axis=0)
    x = c[ix, np.arange(n)].copy()
    x[:, 2] = np.clip(x[:, 2], -max(0., slab), max(0., slab))
    # Shrink only the feasibility-search sets.  Distance geometry below keeps
    # the original radii and slab unchanged.
    inner = np.maximum(0., r - 8. * tol[None, :])
    inner_slab = np.maximum(0., slab - 8. * tol)

    def checked():
        cc, xx, rr = c.astype(np.longdouble), x.astype(np.longdouble), r.astype(np.longdouble)
        distances = np.sqrt(np.sum((cc - xx[None, :, :]) ** 2, axis=-1))
        return ((distances <= rr - tol[None, :]).all(axis=0)
                & (np.abs(xx[:, 2]) <= np.longdouble(slab) - tol))

    ok = checked()
    for _ in range(sweeps):
        active = np.flatnonzero(~ok)
        if not len(active):
            break
        for i in range(len(c)):
            delta = x[active] - c[i, active]
            norm = np.linalg.norm(delta, axis=1)
            factor = np.minimum(1., inner[i, active] / np.maximum(norm, 1e-300))
            x[active] = c[i, active] + delta * factor[:, None]
        x[active, 2] = np.clip(x[active, 2], -inner_slab[active], inner_slab[active])
        ok = checked()
    return x, ok, tol


@lru_cache(maxsize=64)
def _pair_indices(n):
    return np.triu_indices(n,k=1)


def proved_empty_support(centers, radii, slab):
    """Sufficient disjoint-ball/slab certificates, not a complete feasibility test."""
    c=np.asarray(centers,np.longdouble);r=np.asarray(radii,np.longdouble)
    scale=1.+np.max(np.abs(c),axis=(0,2))+np.max(r,axis=0)+abs(slab)
    allowance=np.longdouble(512*np.finfo(float).eps)*scale
    empty=np.any(np.abs(c[:,:,2]) > r + np.longdouble(slab) + allowance[None,:],axis=0)
    one,two=_pair_indices(len(c))
    if len(one):
        separation=np.sqrt(np.sum((c[one]-c[two])**2,axis=-1))
        empty |= np.any(separation > r[one]+r[two]+allowance[None,:],axis=0)
    return empty


def _dual_squared(points, centers, radii, slab, multipliers, upper, lower):
    """Evaluate a dual-feasible bound with explicit roundoff subtraction.

    min ||x-p||^2 subject to ||x-c_i||^2 <= r_i^2 and +/-x_z <= s.
    a = 1+sum(lambda), b = p+sum(lambda*c)-(mu_plus-mu_minus)e_z/2.
    g = ||p||^2+sum(lambda*(||c||^2-r^2))-s*(mu_plus+mu_minus)-||b||^2/a.
    Weak duality gives g <= distance^2 for every nonnegative multiplier.
    """
    ld = np.longdouble
    p, c, r, lam = (np.asarray(v, dtype=ld) for v in (points, centers, radii, multipliers))
    up, lo = np.asarray(upper, dtype=ld), np.asarray(lower, dtype=ld)
    if np.any(lam < 0) or np.any(up < 0) or np.any(lo < 0):
        raise ValueError('Negative multiplier is not dual feasible')
    a = 1. + lam.sum(axis=0)
    b = p + (lam[:, :, None] * c).sum(axis=0)
    b[:, 2] -= (up - lo) / 2.
    term_p = (p * p).sum(axis=1)
    terms_c = lam * ((c * c).sum(axis=-1) - r * r)
    term_s = ld(slab) * (up + lo)
    term_b = (b * b).sum(axis=1) / a
    raw = term_p + terms_c.sum(axis=0) - term_s - term_b
    # All inputs are bounded finite binary64 values.  Long-double evaluation
    # plus a binary64-based allowance is deliberately conservative. This is an
    # analytical certificate under ordinary floating-point arithmetic, not a
    # directed-rounding or formally verified numerical proof.
    magnitude = 1. + np.abs(term_p) + np.abs(terms_c).sum(axis=0) + np.abs(term_s) + np.abs(term_b)
    allowance = ld(512. * np.finfo(float).eps) * magnitude
    safe = raw - allowance
    return np.asarray(safe, float), np.asarray(allowance, float)


def refine_distance_lower(points, centers, radii, slab, *, blocking_distance=.55,
                          max_sweeps=4, max_points=32, witness_sweeps=12):
    """Refine only blocking points, within a fixed dual-iteration budget.

    Returns lower bounds and counters. Proven empty support produces -infinity
    and therefore rejects. Unverified feasibility and unrefined points retain
    the v10 bound, with no new geometry permission. Max-points changes work,
    not the physical support. The emptiness detector is sufficient, incomplete.
    """
    p, c, r = _arrays(points, centers, radii, slab)
    if max_sweeps < 0 or max_points < 0 or witness_sweeps < 0:
        raise ValueError('Nonnegative work limits required')
    old = independent_ball_lower(p, c, r, slab)
    out = old.copy()
    candidates = np.flatnonzero(old < blocking_distance)
    # Lowest blocking bounds are the only ones that can control the guard min.
    inspected = candidates[np.argsort(old[candidates], kind='stable')[:max_points]]
    verified=np.zeros(len(p),dtype=bool);empty=np.zeros(len(p),dtype=bool)
    if len(inspected):
        _, found, _ = feasible_witness(c[:,inspected],r[:,inspected],slab,sweeps=witness_sweeps)
        verified[inspected]=found
        unknown=inspected[~found]
        if len(unknown):
            empty[unknown]=proved_empty_support(c[:,unknown],r[:,unknown],slab)
        verified &= ~empty
    out[empty] = -np.inf
    chosen=inspected[verified[inspected]]
    stats = {'points':len(p), 'verified_support_points':int(verified.sum()),
             'unverified_support_points':int((~verified[inspected] & ~empty[inspected]).sum()),
             'proved_empty_support_points':int(empty.sum()),
             'untouched_support_points':len(p)-len(inspected),
             'refined_points':len(chosen), 'improved_points':0,
             'maximum_improvement':0., 'dual_sweeps':max_sweeps,
             'maximum_roundoff_allowance_squared':0.}
    if not len(chosen) or not max_sweeps:
        return out, stats
    pp, cc, rr = p[chosen], c[:, chosen], r[:, chosen]
    m, n = rr.shape
    lam = np.zeros((m, n)); up = np.zeros(n); lo = np.zeros(n)
    a = np.ones(n); b = pp.copy()
    best = np.zeros(n)
    for _ in range(max_sweeps):
        for i in range(m):
            ai = np.maximum(1., a - lam[i])
            bi = b - lam[i, :, None] * cc[i]
            length = np.linalg.norm(bi - ai[:, None] * cc[i], axis=1)
            new = np.maximum(0., length / np.maximum(rr[i], 1e-15) - ai)
            # A finite cap cannot invalidate weak duality; it only limits fit.
            new = np.minimum(new, 1e8)
            change = new - lam[i]
            b += change[:, None] * cc[i]
            a += change
            lam[i] = new
        bz = b[:, 2] + up / 2.
        new = np.clip(2. * (bz - a * slab), 0., 1e8)
        b[:, 2] -= (new - up) / 2.
        up = new
        bz = b[:, 2] - lo / 2.
        new = np.clip(2. * (-bz - a * slab), 0., 1e8)
        b[:, 2] += (new - lo) / 2.
        lo = new
        dual, allowance = _dual_squared(pp, cc, rr, slab, lam, up, lo)
        best = np.maximum(best, dual)
        stats['maximum_roundoff_allowance_squared'] = max(
            stats['maximum_roundoff_allowance_squared'], float(allowance.max(initial=0.)))
    refined = np.sqrt(np.maximum(0., best))
    improved = np.maximum(old[chosen], refined)
    out[chosen] = improved
    stats['improved_points'] = int(np.sum(improved > old[chosen] + 1e-10))
    stats['maximum_improvement'] = float(np.max(improved - old[chosen], initial=0.))
    return out, stats


def certified_distance_lower(point, centers, radii, slab, **kwargs):
    values, stats = refine_distance_lower(point, centers, radii, slab,
        blocking_distance=float('inf'), max_points=1, **kwargs)
    return float(values[0]), stats


def run_geometry_diagnostics(out):
    """Predeclared synthetic point probes, separated from task policy results."""
    import json
    from pathlib import Path
    from time import perf_counter
    from workcell_r_v08.environment import generate_episode
    from workcell_r_v10.state_bounds import build_state
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    parents=[];records=[];elapsed=[]
    counts={k:0 for k in ('points','verified_support_points','unverified_support_points','untouched_support_points',
        'proved_empty_support_points','refined_points','improved_points')}
    conditional_checks=0;violations=0;gains=[];maximum=0.
    for domain_index,domain in enumerate(('nominal','joint_shift','out_of_bounds')):
        for index in range(12):
            seed=int(np.random.SeedSequence([20261127,1103,domain_index,index]).generate_state(1)[0])
            e=generate_episode(seed,domain,with_labels=False)
            parents.append({'parent':seed,'domain':domain})
            for now in (.12,.48,.96,1.56,2.16):
                state=build_state(e.observations_for_action(0),now)
                if not state.valid:continue
                times=np.repeat(now+np.array([.02,.1,.3,.6,1.]),4)
                points=np.tile(np.array([[0,0,z] for z in (0.,.3,.6,.9)]),(5,1))
                c,r=state.centers_radii(times)
                old=independent_ball_lower(points,c,r,state.slab_bound)
                begin=perf_counter()
                new,stats=refine_distance_lower(points,c,r,state.slab_bound,blocking_distance=.6)
                elapsed.append(perf_counter()-begin)
                for key in counts:counts[key]+=stats[key]
                actual=e.obstacle.position(times)
                inside=(np.linalg.norm(actual[None,:,:]-c,axis=-1)<=r+1e-10).all(axis=0)&(np.abs(actual[:,2])<=state.slab_bound+1e-10)
                distance=np.linalg.norm(points-actual,axis=1)
                conditional_checks+=int(inside.sum())
                violations+=int(np.sum(inside&(new>distance+1e-8)))
                finite=np.isfinite(new)
                gain=new[finite]-old[finite]
                gains.extend(gain.tolist());maximum=max(maximum,float(gain.max(initial=0.)))
                records.append({'parent':seed,'domain':domain,'now':now,
                    'old_lower_m':old.tolist(),'new_lower_m':[float(v) if np.isfinite(v) else None for v in new],
                    'actual_inside_declared_support':inside.tolist(),'actual_distance_m':distance.tolist(),
                    'geometry_counts':stats})
    summary={'status':'SYNTHETIC_GEOMETRY_DIAGNOSTIC','parents':len(parents),'state_queries':len(records),
        'counts':counts,'conditional_truth_bound_checks':conditional_checks,'bound_violations':violations,
        'mean_lower_bound_gain_m':float(np.mean(gains)),'maximum_lower_bound_gain_m':maximum,
        'call_latency_p50_s':float(np.quantile(elapsed,.5)),'call_latency_p95_s':float(np.quantile(elapsed,.95)),
        'call_latency_p99_s':float(np.quantile(elapsed,.99)),
        'scope':'point-probe diagnostic, not an end-to-end task improvement or hardware timing result',
        'empty_set_policy':'sufficient pair/slab emptiness certificates reject; unknown feasibility retains v10 bound',
        'numeric_scope':'nonnegative dual multipliers with long-double evaluation and conservative allowance; not formal interval arithmetic'}
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    (out/'parents.json').write_text(json.dumps(parents,indent=2)+'\n')
    (out/'point_probes.json').write_text(json.dumps(records,indent=2)+'\n')
    return summary


if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True)
    args=parser.parse_args()
    print(json.dumps(run_geometry_diagnostics(args.out),indent=2))
