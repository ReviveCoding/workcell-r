"""Serial arithmetic acceleration with unchanged physical support and certificates.

The optional Numba path disables fastmath and parallel execution. The original
feasibility search, empty-set rejection, and long-double dual certificate remain
the authority. Kernels only update dual-feasible multipliers and forecast
utility. No cache survives a PreparedNative instance (one arrived snapshot).
"""
from collections import OrderedDict
from pathlib import Path
import importlib.util
import math
import os
import sys

import numpy as np

_RUNTIME = Path(os.environ.get("WORKCELL_KERNEL_RUNTIME", str(Path(__file__).resolve().parents[1] / "local" / "runtime")))
if importlib.util.find_spec("numba") is None and (_RUNTIME / "numba").is_dir():
    sys.path.insert(0, str(_RUNTIME))
try:
    from numba import njit
    HAVE_NUMBA = True
except ImportError:
    HAVE_NUMBA = False
    def njit(*args, **kwargs):
        return lambda fn: fn

from priority_kernels import Prepared
from workcell_r_v12 import geometry, planning
from workcell_r_v12.priority_control import Projected, coupled


@njit(cache=False, fastmath=False, nogil=True)
def _dual_sweep(cc, rr, slab, lam, up, lo, a, b):
    """Same coordinate order and multiplier cap as the reference kernel."""
    m, n = rr.shape
    for i in range(m):
        for j in range(n):
            ai = max(1.0, a[j] - lam[i, j])
            d0 = (b[j, 0] - lam[i, j] * cc[i, j, 0]) - ai * cc[i, j, 0]
            d1 = (b[j, 1] - lam[i, j] * cc[i, j, 1]) - ai * cc[i, j, 1]
            d2 = (b[j, 2] - lam[i, j] * cc[i, j, 2]) - ai * cc[i, j, 2]
            length = math.sqrt((d0*d0 + d1*d1) + d2*d2)
            new = min(max(0.0, length / max(rr[i, j], 1e-15) - ai), 1e8)
            change = new - lam[i, j]
            for k in range(3):
                b[j, k] += change * cc[i, j, k]
            a[j] += change
            lam[i, j] = new
    for j in range(n):
        bz = b[j, 2] + up[j] / 2.0
        new = min(max(2.0 * (bz - a[j] * slab), 0.0), 1e8)
        b[j, 2] -= (new - up[j]) / 2.0
        up[j] = new
        bz = b[j, 2] - lo[j] / 2.0
        new = min(max(2.0 * (-bz - a[j] * slab), 0.0), 1e8)
        b[j, 2] += (new - lo[j]) / 2.0
        lo[j] = new


def refine_distance_lower_fast(points, centers, radii, slab, *,
        blocking_distance=.55, max_sweeps=4, max_points=32, witness_sweeps=12):
    if not HAVE_NUMBA:
        return geometry.refine_distance_lower(points, centers, radii, slab,
            blocking_distance=blocking_distance, max_sweeps=max_sweeps,
            max_points=max_points, witness_sweeps=witness_sweeps)
    p, c, r = geometry._arrays(points, centers, radii, slab)
    if max_sweeps < 0 or max_points < 0 or witness_sweeps < 0:
        raise ValueError("Nonnegative work limits required")
    old = geometry.independent_ball_lower(p, c, r, slab)
    out = old.copy()
    candidates = np.flatnonzero(old < blocking_distance)
    inspected = candidates[np.argsort(old[candidates], kind="stable")[:max_points]]
    verified = np.zeros(len(p), dtype=bool)
    empty = np.zeros(len(p), dtype=bool)
    if len(inspected):
        _, found, _ = geometry.feasible_witness(c[:, inspected], r[:, inspected],
            slab, sweeps=witness_sweeps)
        verified[inspected] = found
        unknown = inspected[~found]
        if len(unknown):
            empty[unknown] = geometry.proved_empty_support(c[:, unknown], r[:, unknown], slab)
        verified &= ~empty
    out[empty] = -np.inf
    chosen = inspected[verified[inspected]]
    stats = dict(points=len(p), verified_support_points=int(verified.sum()),
        unverified_support_points=int((~verified[inspected] & ~empty[inspected]).sum()),
        proved_empty_support_points=int(empty.sum()), untouched_support_points=len(p)-len(inspected),
        refined_points=len(chosen), improved_points=0, maximum_improvement=0.,
        dual_sweeps=max_sweeps, maximum_roundoff_allowance_squared=0.)
    if not len(chosen) or not max_sweeps:
        return out, stats
    pp = p[chosen]
    cc, rr = np.ascontiguousarray(c[:, chosen]), np.ascontiguousarray(r[:, chosen])
    m, n = rr.shape
    lam = np.zeros((m, n))
    up, lo = np.zeros(n), np.zeros(n)
    a, b, best = np.ones(n), pp.copy(), np.zeros(n)
    for _ in range(max_sweeps):
        _dual_sweep(cc, rr, float(slab), lam, up, lo, a, b)
        # The native arithmetic never supplies a certificate by itself.
        # The unchanged reference dual evaluator checks nonnegativity and
        # subtracts its original long-double/binary64 arithmetic allowance.
        dual, allowance = geometry._dual_squared(pp, cc, rr, slab, lam, up, lo)
        best = np.maximum(best, dual)
        stats["maximum_roundoff_allowance_squared"] = max(
            stats["maximum_roundoff_allowance_squared"], float(allowance.max(initial=0.)))
    refined = np.sqrt(np.maximum(0., best))
    improved = np.maximum(old[chosen], refined)
    out[chosen] = improved
    stats["improved_points"] = int(np.sum(improved > old[chosen] + 1e-10))
    stats["maximum_improvement"] = float(np.max(improved-old[chosen], initial=0.))
    return out, stats


class PreparedNative(Prepared):
    """One-snapshot cache with exactly the reference outer-set construction."""
    def distance_lower(self, robot, when):
        p = np.ascontiguousarray(np.atleast_2d(robot), dtype=float)
        t = np.ascontiguousarray(np.atleast_1d(when), dtype=float)
        key = (p.shape, p.tobytes(), t.tobytes())
        if key in self.cached_distance:
            return self.cached_distance[key]
        c, r = self.centers_radii(t)
        result, _ = refine_distance_lower_fast(p, c, r, self.slab_bound,
            blocking_distance=self.blocking_distance, max_sweeps=self.max_sweeps,
            max_points=self.max_refined_points)
        result.setflags(write=False)
        return self.remember(self.cached_distance, key, result)


def prepared_joint(base):
    """Compose the unchanged directional support with accelerated base geometry."""
    result = coupled(base)
    if isinstance(result, Projected):
        return Projected(PreparedNative(base), result.x, result.v)
    return result


@njit(cache=False, fastmath=False, nogil=True)
def _forecast_lower(z, dt, packet_centers, ages, errors, speed, slab,
                    velocity_centers, latest_age, latest_error, velocity_radius, acceleration):
    rows, cols = z.shape
    lower = np.zeros((rows, cols))
    for i in range(rows):
        for j in range(cols):
            vertical = max(0.0, abs(z[i, j])-slab)
            value = 0.0
            for k in range(len(ages)):
                x, y, zz = packet_centers[k, i, 0], packet_centers[k, i, 1], packet_centers[k, i, 2]
                radius = errors[k]+speed*(ages[k]+dt[i,j])
                radial = max(0.0, math.sqrt(x*x+y*y)-radius)
                dz = z[i,j]-zz
                ball = math.sqrt((x*x+y*y)+dz*dz)-radius
                value = max(value, max(ball, math.hypot(radial,vertical)))
            if velocity_radius >= 0.0:
                x, y, zz = velocity_centers[i,j,0], velocity_centers[i,j,1], velocity_centers[i,j,2]
                age = latest_age+dt[i,j]
                radius = latest_error+velocity_radius*age+.5*acceleration*age**2
                radial = max(0.0, math.sqrt(x*x+y*y)-radius)
                dz = z[i,j]-zz
                ball = math.sqrt((x*x+y*y)+dz*dz)-radius
                value = max(value,max(ball,math.hypot(radial,vertical)))
            lower[i,j] = value
    return lower


def monitor_utility(plan, state, start, dwell, down_speed, config):
    if not HAVE_NUMBA:
        return planning.monitor_utility(plan,state,start,dwell,down_speed,config)
    if not state.valid:
        return -math.inf, []
    down = planning.motion_duration(config.home_z,config.nominal_amax,down_speed)
    named = dict(descent_mid=start+.55*down, work_arrival=start+down,
                 dwell_mid=start+down+.5*dwell, dwell_end=start+down+dwell)
    labels = config.forecast_probes
    probes = np.asarray([named[x] for x in labels])
    times,z,at,invalid = planning._backup_samples(plan,probes,config)
    dt = times-at[:,None]
    ages = np.asarray([state.now-p.observation.captured_at for p in state.packets])
    errors = np.asarray([p.observation.error_radius for p in state.packets])
    captures = at[None,:]-ages[:,None]
    centers = state.forecast(captures.reshape(-1)).reshape(len(ages),len(at),3)
    velocity_centers = np.zeros((*times.shape,3))
    radius = -1.
    if state.velocity_balls:
        radius = min(state.velocity_balls,key=lambda b:b.radius).radius
        velocity_centers = state.forecast(times.reshape(-1)).reshape((*times.shape,3))
    lower = _forecast_lower(z,dt,centers,ages,errors,state.speed_bound,state.slab_bound,
        velocity_centers,state.now-state.latest.captured_at,state.latest.error_radius,
        radius,state.acceleration_bound)
    margins = lower.min(axis=1)-config.radius
    margins[invalid] = -config.radius
    per_probe = margins.reshape(len(labels),len(config.actuator_models)).min(axis=1)
    records = [dict(phase=name,at=float(t),predicted_monitor_margin=float(m),
        retained_latest_age=float(state.now-state.latest.captured_at),
        retained_error_radius=float(state.latest.error_radius),
        sample_points_per_model=int(times.shape[1]),
        scope="utility_only_sampled_future_history_not_permission")
        for name,t,m in zip(labels,probes,per_probe)]
    return float(per_probe.min()), records


def rank_schedules(state, now, dwell, speeds, config, pending=None):
    """Reference candidate generation/order with only the utility kernel replaced."""
    if not state.valid:
        return []
    options, seen = [], set()
    for profile in planning.profiles_for(speeds,config):
        duration = planning.duration_for(profile,dwell,config)
        releases = (planning._window_times(state,now,dwell,profile,config)
            if config.enable_departure_windows else
            [now+config.planning_budget_s+x for x in config.schedule_wait_offsets])
        if pending is not None and tuple(pending["profile"]) == profile:
            releases.append(max(now+config.planning_budget_s,float(pending["release_at"])))
        for release in sorted(releases):
            if release+duration > config.task_deadline+1e-10:
                continue
            key = (round(release,11),profile)
            if key in seen:
                continue
            seen.add(key)
            plan = planning.phase_nominal_robot(release,dwell,config.horizon,
                config.home_z,config.nominal_amax,*profile)
            margin = planning.mean_margin(plan,state,release,release+duration,config)
            monitor, probes = None, []
            cost = config.schedule_clearance_penalty*max(0.,config.forecast_margin-margin)
            if config.enable_monitor_utility:
                monitor,probes = monitor_utility(plan,state,release,dwell,profile[0],config)
                cost += config.monitor_deficit_weight*max(0.,config.forecast_monitor_margin-monitor)
            cost += config.schedule_completion_time_weight*(release+duration-now)
            options.append(dict(wait_s=float(max(0.,release-now-config.planning_budget_s)),
                release_at=float(release),end_at=float(release+duration),
                speed=profile[0],return_speed=profile[1],profile=profile,
                predicted_distance_margin=margin,predicted_monitor_margin=monitor,
                forecast_probes=probes,utility_cost=float(cost),
                utility_scope="causal_sampled_mean_forecast_not_safety_bound",nominal_plan=plan))
    options.sort(key=lambda x:(x["utility_cost"],x["end_at"],-x["speed"],x["wait_s"]))
    if pending is not None and options and config.retain_departure_plan:
        old = next((x for x in options if tuple(x["profile"]) == tuple(pending["profile"])
            and abs(x["release_at"]-max(now+config.planning_budget_s,pending["release_at"]))<1e-9),None)
        if old is not None and old["utility_cost"] <= options[0]["utility_cost"]+config.plan_switch_improvement:
            options.remove(old)
            options.insert(0,old)
            old["retained_target"] = True
    return options[:config.max_schedule_candidates]


def warmup():
    """Compile serial kernels before an explicitly steady-state benchmark."""
    c = np.zeros((2,2,3))
    r = np.ones((2,2))
    _dual_sweep(c,r,.08,np.zeros((2,2)),np.zeros(2),np.zeros(2),np.ones(2),np.zeros((2,3)))
    _forecast_lower(np.zeros((2,2)),np.zeros((2,2)),np.zeros((2,2,3)),
        np.zeros(2),np.ones(2)*.03,4.,.08,np.zeros((2,2,3)),.02,.03,1.,16.)
