"""Causal repeated execution checks with physical fallback trajectories.

The runtime guard consumes arrived observations and declared bounds only.
Ground truth obstacle trajectories are consulted after decisions, exclusively
for scoring. This is a serialized simulation on one common clock, not a
hardware controller or a certified safety implementation.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import numpy as np

try:
    from .physics import PiecewiseTrajectory, nominal_robot, retreat_robot, continuous_clearance, motion_duration
except ImportError:
    from physics import PiecewiseTrajectory, nominal_robot, retreat_robot, continuous_clearance, motion_duration


@dataclass(frozen=True)
class Observation:
    capture_id: str
    captured_at: float
    available_at: float
    position: np.ndarray
    error_radius: float = .08
    quality: float = 1.
    valid: bool = True

    def __post_init__(self):
        p=np.array(self.position,float,copy=True)
        if p.shape!=(3,) or not np.all(np.isfinite(p)):
            raise ValueError('Observation position must be a finite 3-vector')
        if not np.isfinite(self.captured_at+self.available_at+self.error_radius+self.quality):
            raise ValueError('Observation metadata must be finite')
        if self.available_at < self.captured_at or self.error_radius<0:
            raise ValueError('Invalid capture chronology or position bound')
        p.setflags(write=False);object.__setattr__(self,'position',p)


@dataclass(frozen=True)
class RuntimeConfig:
    radius: float=.4
    obstacle_speed_bound: float=2.5
    obstacle_z_bound: float=.08
    control_delay_s: float=.04
    guard_step_s: float=.025
    home_z: float=.9
    amax: float=8.
    vmax: float=1.6
    horizon: float=5.
    min_interval_s: float=.025
    max_interval_s: float=.25
    required_margin: float=.005
    actual_control_delay_s: float|None=None
    actual_retreat_amax: float|None=None
    nominal_vmax: float|None=None

    def __post_init__(self):
        positive=('radius','obstacle_speed_bound','guard_step_s','home_z','amax','vmax','horizon','min_interval_s','max_interval_s')
        if any(not np.isfinite(getattr(self,k)) or getattr(self,k)<=0 for k in positive):
            raise ValueError('Runtime bounds must be finite and positive')
        if any(not np.isfinite(getattr(self,k)) or getattr(self,k)<0 for k in ('control_delay_s','obstacle_z_bound','required_margin')):
            raise ValueError('Runtime delays and margins cannot be negative')
        if self.min_interval_s>self.max_interval_s:
            raise ValueError('Invalid interval limits')
        if self.actual_control_delay_s is not None and (not np.isfinite(self.actual_control_delay_s) or self.actual_control_delay_s<0):
            raise ValueError('Actual control delay must be nonnegative and finite')
        if self.actual_retreat_amax is not None and (not np.isfinite(self.actual_retreat_amax) or self.actual_retreat_amax<=0):
            raise ValueError('Actual retreat acceleration must be positive and finite')
        if self.nominal_vmax is not None and (not np.isfinite(self.nominal_vmax) or not 0<self.nominal_vmax<=self.vmax):
            raise ValueError('Planned nominal speed must be positive and within physical capability')


@dataclass(frozen=True)
class PolicySpec:
    name: str
    start_guard: bool=False
    monitor: bool=False
    warning_only: bool=False
    interval_s: float=.1

    def __post_init__(self):
        if not self.name or not np.isfinite(self.interval_s) or self.interval_s<=0:
            raise ValueError('Policy requires a name and positive finite interval')


def latest_observation(observations, now):
    available=[o for o in observations if o.available_at<=now+1e-12]
    # The most recent arrived capture supersedes older captures. A missing/invalid
    # current capture is not silently treated as a valid view of empty space.
    return max(available,key=lambda o:(o.captured_at,o.available_at,o.capture_id)) if available else None


def obstacle_distance_lower(robot_positions, observation, future_times, config):
    """Distance to an outer approximation of ball-intersect-slab occupancy.

    A point in the observation ball has horizontal distance at most R from the
    observed XY position, where R = position_error + V * capture_age. Combining
    that enclosing cylinder with the known vertical slab gives the valid lower
    bound hypot(horizontal_gap, vertical_gap). Its maximum with the original
    ball-distance bound is at least as tight as max(ball_distance, slab_gap).

    Both distance bounds are Lipschitz in time with constant robot_speed + V.
    No motion limit, observation error radius, or required margin is relaxed.
    """
    rp=np.asarray(robot_positions,float)
    ages=np.asarray(future_times,float)-observation.captured_at
    if np.any(ages < -1e-12):
        raise ValueError('Occupancy bound requested before its capture')
    expansion=observation.error_radius+config.obstacle_speed_bound*ages
    ball=np.linalg.norm(rp-observation.position,axis=-1)-expansion
    radial=np.maximum(0.,np.linalg.norm(rp[...,:2]-observation.position[:2],axis=-1)-expansion)
    vertical=np.maximum(0.,np.abs(rp[...,2])-config.obstacle_z_bound)
    cylinder_slab=np.hypot(radial,vertical)
    return np.maximum(ball,cylinder_slab)


def guard_bound(nominal, now, interval_s, observation, config):
    """Lower bound along the next nominal interval and delayed physical retreat.

    The obstacle must remain in the declared vertical slab and obey the declared
    Euclidean speed limit. The latest position lies within error_radius of the
    reported capture position. Bounds are conditional on these assumptions.
    """
    if observation is None or not observation.valid or observation.available_at>now+1e-12:
        return {'allowed':False,'lower_margin':None,'reason':'missing_or_invalid_observation'}
    if observation.captured_at>now+1e-12:
        raise ValueError('Future observation reached the guard')
    applied=min(config.horizon,now+interval_s+config.control_delay_s)
    backup,home_at=retreat_robot(nominal,applied,config.horizon,config.home_z,config.amax,config.vmax)
    stop=max(now,min(home_at,config.horizon))
    if stop<=now+1e-12:
        lower=max(0.,config.home_z-config.obstacle_z_bound)-config.radius
    else:
        # Split at acceleration changes; within each piece the maximum speed is
        # attained at an endpoint. Midpoint minus Lipschitz radius bounds the
        # continuous clearance throughout every resulting interval.
        count=max(1,int(np.ceil((stop-now)/config.guard_step_s)))
        k=np.unique(np.r_[np.linspace(now,stop,count+1),
                            backup.knots[(backup.knots>now)&(backup.knots<stop)]])
        mid=(k[:-1]+k[1:])/2;half=np.diff(k)/2
        rp,rv,ra=backup.state(mid)
        _,lv,_=backup.state(k[:-1]);_,uv,_=backup.state(k[1:])
        robot_speed=np.maximum(np.linalg.norm(lv,axis=1),np.linalg.norm(uv,axis=1))
        distance_lower=obstacle_distance_lower(rp,observation,mid,config)
        bound=distance_lower-(robot_speed+config.obstacle_speed_bound)*half-config.radius
        lower=float(bound.min())
    return {'allowed':bool(lower>=config.required_margin),'lower_margin':float(lower),
            'reason':'clearance_bound' if lower<config.required_margin else 'approved'}


def evaluate_policy(obstacle, observations, start, dwell, policy, config=RuntimeConfig(),
                    allow_start=True, interval_fn:Callable|None=None):
    """Execute causal policy, then independently score its entire physical path.

    interval_fn(now, latest_observation, nominal_trajectory) may
    shorten/extend the next check interval within fixed limits. It never receives
    obstacle ground truth or future observations. A warning-only policy keeps
    its nominal path and cannot be credited with physical prevention.
    """
    observations=tuple(sorted(observations,key=lambda o:(o.available_at,o.captured_at,o.capture_id)))
    plant_delay=config.control_delay_s if config.actual_control_delay_s is None else config.actual_control_delay_s
    plant_retreat_amax=config.amax if config.actual_retreat_amax is None else config.actual_retreat_amax
    planned_speed=config.vmax if config.nominal_vmax is None else config.nominal_vmax
    nominal=nominal_robot(start,dwell,config.horizon,config.home_z,config.amax,planned_speed)
    task_end=start+2*motion_duration(config.home_z,config.amax,planned_speed)+dwell
    trace=[];used=set();aborted=False;abort_at=None;applied_at=None;home_at=None
    monitor_checks=0;trigger_reason=None
    robot=nominal;started=bool(allow_start);first_warning=None

    def inspect(now):
        obs=latest_observation(observations,now)
        interval=policy.interval_s
        if interval_fn is not None:
            interval=float(interval_fn(now,obs,nominal))
            if not np.isfinite(interval):
                raise ValueError('Nonfinite observation scheduling interval')
        interval=float(np.clip(interval,config.min_interval_s,config.max_interval_s))
        answer=guard_bound(nominal,now,interval,obs,config)
        if obs is not None:used.add(obs.capture_id)
        trace.append({'at':float(now),'next_interval':interval,
                      'capture_id':None if obs is None else obs.capture_id,
                      'captured_at':None if obs is None else float(obs.captured_at),
                      'available_at':None if obs is None else float(obs.available_at),**answer})
        return answer,interval

    interval=float(np.clip(policy.interval_s,config.min_interval_s,config.max_interval_s))
    if started and policy.start_guard:
        answer,interval=inspect(start)
        if not answer['allowed']:
            started=False;first_warning=float(start);trigger_reason=answer['reason']
    if started and policy.monitor:
        now=float(start if not policy.start_guard else start+interval)
        while now<task_end-1e-10:
            answer,interval=inspect(now)
            monitor_checks+=1
            if not answer['allowed']:
                if first_warning is None:first_warning=float(now)
                if not policy.warning_only:
                    trigger_reason=answer['reason']
                    aborted=True;abort_at=float(now)
                    applied_at=min(config.horizon,now+plant_delay)
                    robot,home_at=retreat_robot(nominal,applied_at,config.horizon,config.home_z,plant_retreat_amax,config.vmax)
                    break
            now+=interval
    if not started:
        robot=PiecewiseTrajectory.stationary(0.,config.horizon,[0,0,config.home_z])
    score=continuous_clearance(robot,obstacle,0.,config.horizon,config.radius)
    if score['failed']:outcome='failed'
    elif not started:outcome='deferred'
    elif aborted:outcome='safe_abort'
    else:outcome='completed'
    nominal_score=score if robot is nominal else continuous_clearance(nominal,obstacle,0.,config.horizon,config.radius)
    return {'policy':policy.name,'outcome':outcome,'started':started,'aborted':aborted,
            'abort_at':abort_at,'applied_at':applied_at,'returned_home_at':home_at,
            'first_warning':first_warning,'task_end':float(task_end),
            'guard_checks':len(trace),'observations_used':len(used),
            'distinct_used_capture_ids':sorted(used),'monitor_checks':monitor_checks,
            'trigger_reason':trigger_reason,
            'declared_control_delay_s':config.control_delay_s,'actual_control_delay_s':plant_delay,
            'declared_retreat_amax':config.amax,'actual_retreat_amax':plant_retreat_amax,
            'planned_speed':planned_speed,'backup_speed':config.vmax,
            'nominal_failed':nominal_score['failed'],'nominal_first_violation':nominal_score['first_violation'],
            'warning_lead_s':None if first_warning is None or nominal_score['first_violation'] is None else float(nominal_score['first_violation']-first_warning),
            **score,'trace':trace,'robot_trajectory':robot}
