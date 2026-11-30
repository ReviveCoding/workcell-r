"""Continuous piecewise-quadratic motion for the Workcell-R v0.8 pilot.

The simulator is deliberately low dimensional. A point tool moves vertically
between a protected home and a work position; obstacle motion is supplied by
the scenario. Acceleration is constant within each trajectory segment. The
continuous distance evaluator considers stationary points of a quartic, rather
than treating sampled positions as a collision certificate.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np
from scipy.optimize import brentq


@dataclass(frozen=True)
class PiecewiseTrajectory:
    knots: np.ndarray
    positions: np.ndarray
    velocities: np.ndarray
    accelerations: np.ndarray

    def __post_init__(self):
        arrays = [np.array(x, dtype=float, copy=True) for x in
                  (self.knots, self.positions, self.velocities, self.accelerations)]
        k, p, v, a = arrays
        if k.ndim != 1 or len(k) < 2 or np.any(np.diff(k) <= 0):
            raise ValueError('Trajectory knots must strictly increase')
        if p.shape != (len(k), 3) or v.shape != p.shape or a.shape != (len(k)-1, 3):
            raise ValueError('Trajectory arrays have inconsistent shapes')
        if not all(np.all(np.isfinite(x)) for x in arrays):
            raise ValueError('Trajectory contains nonfinite values')
        dt = np.diff(k)[:, None]
        if not np.allclose(p[1:], p[:-1]+v[:-1]*dt+.5*a*dt**2, atol=2e-9, rtol=0):
            raise ValueError('Trajectory positions are discontinuous')
        if not np.allclose(v[1:], v[:-1]+a*dt, atol=2e-9, rtol=0):
            raise ValueError('Trajectory velocities are discontinuous')
        for name, arr in zip(('knots','positions','velocities','accelerations'), arrays):
            arr.setflags(write=False)
            object.__setattr__(self, name, arr)

    @classmethod
    def from_accelerations(cls, knots, initial_position, initial_velocity, accelerations):
        k = np.asarray(knots, float)
        a = np.asarray(accelerations, float)
        p = np.empty((len(k), 3)); v = np.empty_like(p)
        p[0] = initial_position; v[0] = initial_velocity
        for j, dt in enumerate(np.diff(k)):
            p[j+1] = p[j]+v[j]*dt+.5*a[j]*dt**2
            v[j+1] = v[j]+a[j]*dt
        return cls(k, p, v, a)

    @classmethod
    def stationary(cls, start, end, position):
        return cls.from_accelerations([start, end], position, np.zeros(3), np.zeros((1,3)))

    def state(self, times):
        t = np.asarray(times, float)
        if np.any(t < self.knots[0]-1e-10) or np.any(t > self.knots[-1]+1e-10):
            raise ValueError('State requested outside the defined trajectory')
        t = np.clip(t, self.knots[0], self.knots[-1])
        idx = np.clip(np.searchsorted(self.knots, t, side='right')-1, 0, len(self.knots)-2)
        d = np.expand_dims(t-self.knots[idx], axis=-1)
        p = self.positions[idx]+self.velocities[idx]*d+.5*self.accelerations[idx]*d*d
        v = self.velocities[idx]+self.accelerations[idx]*d
        return p, v, self.accelerations[idx]

    def position(self, times):
        return self.state(times)[0]

    def prefix(self, until):
        if until <= self.knots[0] or until > self.knots[-1]:
            raise ValueError('Invalid trajectory prefix endpoint')
        k = np.r_[self.knots[self.knots < until], until]
        p, v, _ = self.state(k)
        _, _, a = self.state(k[:-1])
        return PiecewiseTrajectory(k, p, v, a)


class _Builder:
    def __init__(self, time, position, velocity=None):
        self.k = [float(time)]
        self.p = [np.asarray(position, float).copy()]
        self.v = [np.zeros(3) if velocity is None else np.asarray(velocity, float).copy()]
        self.a = []

    def append(self, duration, acceleration):
        duration = float(duration)
        if duration < -1e-10:
            raise ValueError('Negative motion duration')
        if duration <= 1e-12:
            return
        acc = np.asarray(acceleration, float)
        self.p.append(self.p[-1]+self.v[-1]*duration+.5*acc*duration**2)
        self.v.append(self.v[-1]+acc*duration)
        self.a.append(acc)
        self.k.append(self.k[-1]+duration)

    def trajectory(self):
        return PiecewiseTrajectory(self.k, self.p, self.v, self.a)


def _rest_move(builder, target, amax, vmax):
    if abs(builder.v[-1][2]) > 1e-8:
        raise ValueError('Rest-to-rest motion requires zero initial velocity')
    distance = float(target-builder.p[-1][2])
    if abs(distance) <= 1e-12:
        return
    sign = math.copysign(1., distance)
    d = abs(distance)
    peak = min(vmax, math.sqrt(d*amax))
    ta = peak/amax
    tc = max(0., (d-peak*peak/amax)/peak)
    builder.append(ta, [0,0,sign*amax])
    builder.append(tc, [0,0,0])
    builder.append(ta, [0,0,-sign*amax])


def motion_duration(distance=.9, amax=8., vmax=1.6):
    peak = min(vmax, math.sqrt(abs(distance)*amax))
    return 0. if peak == 0 else 2*peak/amax+max(0., (abs(distance)-peak*peak/amax)/peak)


def nominal_robot(start, dwell, horizon=5., home_z=.9, amax=8., vmax=1.6, beginning=0.):
    """Home -> work -> dwell -> home, including finite acceleration/braking."""
    if start < beginning or dwell < 0 or amax <= 0 or vmax <= 0 or home_z <= 0:
        raise ValueError('Invalid nominal motion parameters')
    b = _Builder(beginning, [0,0,home_z])
    b.append(start-beginning, [0,0,0])
    _rest_move(b, 0., amax, vmax)
    b.append(dwell, [0,0,0])
    _rest_move(b, home_z, amax, vmax)
    if b.k[-1] > horizon+1e-10:
        raise ValueError('Nominal task does not fit the evaluation horizon')
    b.append(horizon-b.k[-1], [0,0,0])
    return b.trajectory()


def _upward_to_home(builder, home_z, amax, vmax):
    """Brake downward motion, then retreat with finite acceleration/deceleration."""
    speed = float(builder.v[-1][2])
    if speed < -1e-12:
        builder.append(-speed/amax, [0,0,amax])
        speed = float(builder.v[-1][2])
    remaining = float(home_z-builder.p[-1][2])
    if remaining < -1e-8 or speed*speed/(2*amax) > remaining+1e-8:
        # A degraded brake can overshoot the nominal home. Continue the actual
        # dynamics until rest, then return from above; never teleport or clamp.
        if speed > 1e-12:
            builder.append(speed/amax,[0,0,-amax])
        _rest_move(builder,home_z,amax,vmax)
        return
    if remaining <= 1e-12 and abs(speed) <= 1e-10:
        return
    peak = min(vmax, math.sqrt(max(0., amax*remaining+.5*speed*speed)))
    if peak < speed-1e-9:
        raise ValueError('Infeasible retreat initial velocity')
    ta = max(0., (peak-speed)/amax)
    distance_acc = (peak*peak-speed*speed)/(2*amax)
    distance_dec = peak*peak/(2*amax)
    cruise = max(0., (remaining-distance_acc-distance_dec)/max(peak,1e-15))
    builder.append(ta, [0,0,amax])
    builder.append(cruise, [0,0,0])
    builder.append(peak/amax, [0,0,-amax])


def retreat_robot(nominal, applied_at, horizon=None, home_z=.9, amax=8., vmax=1.6):
    """Keep the nominal prefix through actuation delay; then actually retreat."""
    horizon = nominal.knots[-1] if horizon is None else horizon
    if applied_at < nominal.knots[0] or applied_at > horizon:
        raise ValueError('Retreat application time is outside the trajectory')
    p, v, _ = nominal.state(applied_at)
    if applied_at == horizon:
        if np.linalg.norm(p-np.array([0.,0.,home_z]))>1e-8 or np.linalg.norm(v)>1e-8:
            raise ValueError('No time remains for the required physical retreat')
        return nominal if horizon==nominal.knots[-1] else nominal.prefix(horizon), float(horizon)
    b = _Builder(applied_at, p, v)
    _upward_to_home(b, home_z, amax, vmax)
    completed_at = b.k[-1]
    if completed_at > horizon+1e-10:
        raise ValueError('Retreat does not fit the evaluation horizon')
    b.append(horizon-b.k[-1], [0,0,0])
    tail = b.trajectory()
    if applied_at <= nominal.knots[0]+1e-12:
        return tail, completed_at
    prefix = nominal.prefix(applied_at)
    return PiecewiseTrajectory(np.r_[prefix.knots, tail.knots[1:]],
                               np.vstack([prefix.positions,tail.positions[1:]]),
                               np.vstack([prefix.velocities,tail.velocities[1:]]),
                               np.vstack([prefix.accelerations,tail.accelerations])), completed_at


def _stationary_times(p, v, a, duration):
    coeff = np.array([np.dot(a,a), 3*np.dot(v,a),
                      2*(np.dot(v,v)+np.dot(p,a)), 2*np.dot(p,v)])
    nz = np.flatnonzero(np.abs(coeff) > 1e-15)
    if not len(nz):
        return np.array([],float)
    coeff = coeff[nz[0]:]
    if len(coeff)==1:
        return np.array([],float)
    roots = np.roots(coeff) if len(coeff) > 2 else np.array([-coeff[1]/coeff[0]])
    return np.sort(np.array([float(r.real) for r in roots
                             if abs(r.imag) <= 1e-9 and 0 < r.real < duration]))


def continuous_clearance(first, second, start=None, end=None, radius=.4):
    """Exact polynomial extrema in real arithmetic; no formal floating-point proof.

    Boundary contact alone is not a violation. First violation is the infimum
    of times with strictly negative clearance. A Lipschitz lower bound prunes
    segments only when they cannot improve the known minimum.
    """
    start = max(first.knots[0],second.knots[0]) if start is None else start
    end = min(first.knots[-1],second.knots[-1]) if end is None else end
    if end <= start:
        raise ValueError('Nonempty evaluation interval required')
    k = np.unique(np.r_[start,end,first.knots[(first.knots>start)&(first.knots<end)],
                         second.knots[(second.knots>start)&(second.knots<end)]])
    p1,v1,a1 = first.state(k[:-1]); p2,v2,a2 = second.state(k[:-1])
    p=p1-p2;v=v1-v2;a=a1-a2;dt=np.diff(k)
    right=p+v*dt[:,None]+.5*a*dt[:,None]**2
    mid=p+v*(.5*dt[:,None])+.5*a*(.5*dt[:,None])**2
    speed=np.maximum(np.linalg.norm(v,axis=1),np.linalg.norm(v+a*dt[:,None],axis=1))
    lower=np.maximum(0.,np.linalg.norm(mid,axis=1)-speed*dt/2)
    left_norm=np.linalg.norm(p,axis=1);right_norm=np.linalg.norm(right,axis=1)
    best=float(min(left_norm.min(),right_norm.min()))
    best_time=float(k[np.argmin(np.r_[left_norm,right_norm[-1]])])
    first_violation=None
    for j in np.flatnonzero(lower <= max(best,radius)+1e-12):
        candidates=np.r_[0.,_stationary_times(p[j],v[j],a[j],dt[j]),dt[j]]
        norms=np.linalg.norm(p[j]+v[j]*candidates[:,None]+.5*a[j]*candidates[:,None]**2,axis=1)
        loc=int(np.argmin(norms))
        if norms[loc] < best:
            best=float(norms[loc]);best_time=float(k[j]+candidates[loc])
        if first_violation is None and np.any(norms<radius):
            first_inside=int(np.flatnonzero(norms<radius)[0])
            if first_inside == 0:
                first_violation=float(k[j])
            else:
                lo,hi=candidates[first_inside-1:first_inside+1]
                fn=lambda u: np.linalg.norm(p[j]+v[j]*u+.5*a[j]*u*u)-radius
                crossing=lo if fn(lo)<=0 else brentq(fn,float(lo),float(hi),xtol=1e-13)
                first_violation=float(k[j]+crossing)
    return {'minimum_margin':best-radius,'minimum_at':best_time,
            'failed':bool(best<radius),'first_violation':first_violation,
            'continuous_segments':len(dt)}
