"""Causal, utility-only departure planning for Workcell-R v0.11.

No function in this module reads an Episode, its domain/case, a future packet,
or obstacle truth. Predictions rank plans; only the separate physical guard
can authorize motion. Sampled forecast margins are deliberately not called
safety bounds.
"""
from __future__ import annotations

import math
import numpy as np

from workcell_r_v08.physics import (PiecewiseTrajectory, motion_duration,
    nominal_robot, _Builder, _rest_move)


def phase_nominal_robot(start, dwell, horizon, home_z, amax, down_speed, up_speed):
    """Finite-acceleration home/work/full-dwell/home with separate phase caps."""
    if abs(down_speed-up_speed) < 1e-14:
        return nominal_robot(start, dwell, horizon, home_z, amax, down_speed)
    if any(not np.isfinite(x) or x <= 0 for x in (horizon, home_z, amax, down_speed, up_speed)):
        raise ValueError('Invalid phase speed profile')
    if not np.isfinite(start+dwell) or start < 0 or dwell < 0:
        raise ValueError('Invalid departure or dwell')
    b = _Builder(0., [0., 0., home_z])
    b.append(start, [0., 0., 0.])
    _rest_move(b, 0., amax, down_speed)
    b.append(dwell, [0., 0., 0.])
    _rest_move(b, home_z, amax, up_speed)
    if b.k[-1] > horizon+1e-10:
        raise ValueError('Nominal task does not fit the evaluation horizon')
    b.append(horizon-b.k[-1], [0., 0., 0.])
    return b.trajectory()


def profiles_for(speeds, config):
    profiles = [(float(s), float(s)) for s in speeds]
    profiles += [(float(a), float(b)) for a,b in config.phase_speed_profiles
                 if a in speeds]
    return tuple(dict.fromkeys(profiles))


def duration_for(profile, dwell, config):
    down, up = profile
    return (motion_duration(config.home_z,config.nominal_amax,down)+dwell+
            motion_duration(config.home_z,config.nominal_amax,up))


def minimum_duration(speeds, dwell, config):
    return min(duration_for(p,dwell,config) for p in profiles_for(speeds,config))


def mean_margin(plan,state,begin,end,config):
    ts=np.linspace(begin,end,max(3,int(math.ceil((end-begin)/.04))+1))
    return float((np.linalg.norm(plan.position(ts)-state.forecast(ts),axis=1)-config.radius).min())


def _backup_samples(plan,probes,config):
    """Vectorized exact critical samples of vertical backup kinematics.

    Samples do not certify the continuous interval. They cheaply estimate a
    future monitor's chance of accepting a plan. Upward overshoot profiles
    receive a deliberately pessimistic utility penalty and still go through
    the actual guard unchanged if selected.
    """
    n=len(probes);models=np.asarray(config.actuator_models,float)
    starts=np.repeat(np.asarray(probes,float),len(models))
    delays=np.tile(models[:,0],n);acc=np.tile(models[:,1],n)
    applied=np.minimum(config.horizon,starts+2*config.planning_budget_s+config.interval_s+delays)
    pp,vv,_=plan.state(applied);z=pp[:,2];vel=vv[:,2]
    braking=np.maximum(0.,-vel)/acc
    rest_at=applied+braking
    rest_z=z+vel*braking+.5*acc*braking**2
    up_vel=np.maximum(0.,vel)
    remaining=np.maximum(0.,config.home_z-rest_z)
    overshoot=(rest_z>config.home_z+1e-8)|(up_vel**2/(2*acc)>remaining+1e-8)
    peak=np.minimum(config.backup_speed,np.sqrt(np.maximum(0.,acc*remaining+.5*up_vel**2)))
    ta=np.maximum(0.,(peak-up_vel)/acc)
    da=up_vel*ta+.5*acc*ta**2
    td=peak/acc
    cruise=np.maximum(0.,(remaining-da-.5*acc*td**2)/np.maximum(peak,1e-15))
    acc_end=rest_at+ta;cruise_end=acc_end+cruise;home=cruise_end+td
    times=np.stack((starts,(starts+applied)/2,applied,
                    applied+braking/2,rest_at,
                    rest_at+ta/2,acc_end,acc_end+cruise/2,cruise_end,
                    cruise_end+td/2,home),axis=1)
    z_nom=plan.position(np.minimum(times[:,:3],config.horizon))[:,:,2]
    heights=np.stack((z_nom[:,0],z_nom[:,1],z,
                    z+vel*braking/2+.5*acc*(braking/2)**2,rest_z,
                    rest_z+up_vel*ta/2+.5*acc*(ta/2)**2,rest_z+da,
                    rest_z+da+peak*cruise/2,rest_z+da+peak*cruise,
                    rest_z+da+peak*cruise+peak*td/2-.5*acc*(td/2)**2,
                    np.full_like(z,config.home_z)),axis=1)
    invalid=overshoot|(home>config.horizon+1e-10)
    return times,heights,starts,invalid


def monitor_utility(plan,state,start,dwell,down_speed,config):
    """Predict sampled future-monitor margins from currently arrived evidence.

    A rolling hypothetical packet history retains each current packet's age,
    error radius and the tightest observed velocity radius. Its centers follow
    the current causal mean forecast. It assumes future data of similar quality,
    not knowledge that those packets will arrive. The actual state is never
    mutated or replaced by these hypothetical values.
    """
    if not state.valid:return -math.inf,[]
    down=motion_duration(config.home_z,config.nominal_amax,down_speed)
    named={'descent_mid':start+.55*down,'work_arrival':start+down,
           'dwell_mid':start+down+.5*dwell,'dwell_end':start+down+dwell}
    labels=config.forecast_probes
    probes=np.asarray([named[x] for x in labels])
    times,z,at,invalid=_backup_samples(plan,probes,config)
    dt=times-at[:,None]
    rp=np.zeros((*times.shape,3));rp[:,:,2]=z
    lower=np.zeros(times.shape)
    vertical=np.maximum(0.,np.abs(z)-state.slab_bound)
    ages=[]
    # Reuse the existing joint position supports in the forecast. No synthetic
    # capture-name reconstruction or fictitious map-cancellation credit.
    for packet in state.packets:
        obs=packet.observation;age=state.now-obs.captured_at
        ages.append(float(age))
        capture=at-age
        center=state.forecast(capture)
        radius=obs.error_radius+state.speed_bound*(age+dt)
        radial=np.maximum(0.,np.linalg.norm(center[:,:2],axis=1)[:,None]-radius)
        ball=np.linalg.norm(rp-center[:,None,:],axis=2)-radius
        lower=np.maximum(lower,np.maximum(ball,np.hypot(radial,vertical)))
    if state.velocity_balls:
        age=state.now-state.latest.captured_at
        vb=min(state.velocity_balls,key=lambda x:x.radius)
        center=state.forecast(times.reshape(-1)).reshape((*times.shape,3))
        radius=state.latest.error_radius+vb.radius*(age+dt)+.5*state.acceleration_bound*(age+dt)**2
        radial=np.maximum(0.,np.linalg.norm(center[:,:,:2],axis=2)-radius)
        ball=np.linalg.norm(rp-center,axis=2)-radius
        lower=np.maximum(lower,np.maximum(ball,np.hypot(radial,vertical)))
    margins=lower.min(axis=1)-config.radius
    margins[invalid]=-config.radius
    per_probe=margins.reshape(len(labels),len(config.actuator_models)).min(axis=1)
    records=[{'phase':name,'at':float(t),'predicted_monitor_margin':float(m),
              'retained_latest_age':float(state.now-state.latest.captured_at),
              'retained_error_radius':float(state.latest.error_radius),
              'sample_points_per_model':int(times.shape[1]),
              'scope':'utility_only_sampled_future_history_not_permission'}
             for name,t,m in zip(labels,probes,per_probe)]
    return float(per_probe.min()),records


def _window_times(state,now,dwell,profile,config):
    """Causal mean-clearance intervals; candidates include their boundaries."""
    earliest=now+config.planning_budget_s
    latest=config.task_deadline-duration_for(profile,dwell,config)
    if latest<earliest-1e-10:return []
    if latest<=earliest+1e-10:return [earliest]
    count=max(2,int(math.ceil((latest-earliest)/config.departure_grid_s))+1)
    grid=np.linspace(earliest,latest,count)
    down=motion_duration(config.home_z,config.nominal_amax,profile[0])
    # Whole work/dwell exposure, using causal mean motion only. Descent/return
    # and future monitor utility are evaluated on the full shortlisted paths.
    offsets=np.linspace(down*.65,down+dwell,max(3,int(math.ceil((down*.35+dwell)/.1))+1))
    times=(grid[:,None]+offsets).reshape(-1)
    obs=state.forecast(times).reshape(len(grid),len(offsets),3)
    # A work-plane proxy is intentionally stricter than the high approach.
    clearance=np.linalg.norm(obs,axis=-1).min(axis=1)-config.radius
    feasible=clearance>=config.forecast_margin
    points={float(earliest),float(latest)}
    padded=np.r_[False,feasible,False]
    starts=np.flatnonzero(np.diff(padded.astype(int))==1)
    ends=np.flatnonzero(np.diff(padded.astype(int))==-1)-1
    for a,b in zip(starts,ends):
        points.update((float(grid[a]),float((grid[a]+grid[b])/2),float(grid[b])))
    # Include locally best proxy time even when no interval passes.
    points.add(float(grid[int(np.argmax(clearance))]))
    return sorted(points)


def rank_schedules(state,now,dwell,speeds,config,pending=None):
    if not state.valid:return []
    options=[];seen=set()
    for profile in profiles_for(speeds,config):
        duration=duration_for(profile,dwell,config)
        releases=(_window_times(state,now,dwell,profile,config) if config.enable_departure_windows
                  else [now+config.planning_budget_s+x for x in config.schedule_wait_offsets])
        if pending is not None and tuple(pending['profile'])==profile:
            releases.append(max(now+config.planning_budget_s,float(pending['release_at'])))
        for release in sorted(releases):
            if release+duration>config.task_deadline+1e-10:continue
            key=(round(release,11),profile)
            if key in seen:continue
            seen.add(key)
            plan=phase_nominal_robot(release,dwell,config.horizon,config.home_z,
                                     config.nominal_amax,*profile)
            margin=mean_margin(plan,state,release,release+duration,config)
            monitor=None;probes=[]
            cost=config.schedule_clearance_penalty*max(0.,config.forecast_margin-margin)
            if config.enable_monitor_utility:
                monitor,probes=monitor_utility(plan,state,release,dwell,profile[0],config)
                cost+=config.monitor_deficit_weight*max(0.,config.forecast_monitor_margin-monitor)
            cost+=config.schedule_completion_time_weight*(release+duration-now)
            options.append({'wait_s':float(max(0.,release-now-config.planning_budget_s)),
                'release_at':float(release),'end_at':float(release+duration),
                'speed':profile[0],'return_speed':profile[1],'profile':profile,
                'predicted_distance_margin':margin,'predicted_monitor_margin':monitor,
                'forecast_probes':probes,'utility_cost':float(cost),
                'utility_scope':'causal_sampled_mean_forecast_not_safety_bound','nominal_plan':plan})
    options.sort(key=lambda x:(x['utility_cost'],x['end_at'],-x['speed'],x['wait_s']))
    # Bound actual-guard candidate work; the shortlist contains the globally
    # best forecast candidates, plus a retained target when hysteresis applies.
    if pending is not None and options and config.retain_departure_plan:
        old=next((x for x in options if tuple(x['profile'])==tuple(pending['profile']) and
                  abs(x['release_at']-max(now+config.planning_budget_s,pending['release_at']))<1e-9),None)
        if old is not None and old['utility_cost']<=options[0]['utility_cost']+config.plan_switch_improvement:
            options.remove(old);options.insert(0,old)
            old['retained_target']=True
    return options[:config.max_schedule_candidates]


def opportunity_score(option):
    """Comparable causal clearance opportunity, independent of time preference."""
    monitor=option.get('predicted_monitor_margin')
    return float(option['predicted_distance_margin'] if monitor is None else
                 min(option['predicted_distance_margin'],monitor))


def retry_improved(option,state,reference,config):
    if reference is None:return True
    fresh=bool(state.valid and state.latest.captured_at>reference['captured_at']+1e-12)
    improvement=opportunity_score(option)-reference['score']
    return bool(fresh and improvement>=config.retry_min_margin_improvement)
