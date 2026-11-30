"""Workcell-R v0.11 causal performance planning and bounded supervision.

This is a controlled simulator. A reserved decision budget and an independent
deadline watchdog are modeled explicitly, not asserted to exist on hardware.
Actuator uncertainty is an explicit finite catalog, never an unproved claim
that the largest delay and smallest brake produce the worst single path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from time import perf_counter
import math
import numpy as np

from workcell_r_v08.physics import (PiecewiseTrajectory, nominal_robot,
    retreat_robot, continuous_clearance, motion_duration)
from workcell_r_v08.runtime import Observation
from .state_bounds import build_state, StateBuilder, observed_motion_consistency, tighten_state, obstacle_speed_upper
from .planning import (rank_schedules, profiles_for, minimum_duration,
                       opportunity_score, retry_improved)


@dataclass(frozen=True)
class ControllerConfig:
    radius: float=.4
    obstacle_speed_bound: float=2.5
    obstacle_acceleration_bound: float=8.
    obstacle_z_bound: float=.08
    home_z: float=.9
    nominal_amax: float=8.
    backup_speed: float=1.6
    actuator_models: tuple[tuple[float, float], ...]=((.04, 8.),)
    actual_control_delay_s: float=.04
    actual_retreat_amax: float=8.
    horizon: float=5.
    task_deadline: float=5.
    interval_s: float=.1
    planning_budget_s: float=.01
    coarse_step_s: float=.025
    fine_step_s: float=.005
    required_margin: float=.005
    max_refinement_rounds: int=3
    max_history: int=10
    wait_step_s: float=.1
    candidate_speeds: tuple[float, ...]=(.8, .6)
    retry_limit: int=1
    forecast_margin: float=.05
    forecast_monitor_margin: float=.005
    forecast_probes: tuple[str, ...]=('descent_mid','work_arrival','dwell_mid','dwell_end')
    shared_map: bool=True
    record_state: bool=False
    enforce_compute_budget: bool=True
    enable_cache: bool=True
    max_capture_age_s: float|None=None
    require_motion_consistency: bool=False
    schedule_wait_offsets: tuple[float, ...]=(0., .12, .36, .6)
    schedule_clearance_penalty: float=4.
    schedule_completion_time_weight: float=.05
    enable_monitor_utility: bool=False
    enable_departure_windows: bool=False
    retain_departure_plan: bool=False
    conditional_retry: bool=False
    phase_speed_profiles: tuple[tuple[float,float], ...]=()
    geometry_tightening: bool=False
    monitor_deficit_weight: float=4.
    departure_grid_s: float=.1
    plan_switch_improvement: float=.03
    retry_min_margin_improvement: float=.015
    max_schedule_candidates: int=12
    early_reject_catalog: bool=False

    def __post_init__(self):
        for name in ('radius','obstacle_speed_bound','home_z','nominal_amax','backup_speed',
                     'horizon','task_deadline','interval_s','planning_budget_s','coarse_step_s',
                     'fine_step_s','wait_step_s','actual_retreat_amax'):
            if not np.isfinite(getattr(self,name)) or getattr(self,name)<=0:
                raise ValueError('Expected positive finite '+name)
        if not 0 < self.fine_step_s <= self.coarse_step_s:
            raise ValueError('Invalid refinement grid')
        nonnegative=('obstacle_acceleration_bound','obstacle_z_bound','required_margin',
                     'actual_control_delay_s','forecast_margin','forecast_monitor_margin')
        if any(not np.isfinite(getattr(self,n)) or getattr(self,n)<0 for n in nonnegative):
            raise ValueError('Invalid nonnegative physical bound')
        if self.task_deadline > self.horizon:
            raise ValueError('Invalid deadline/acceleration')
        if not self.actuator_models or any(d<0 or a<=0 or not np.isfinite(d+a) for d,a in self.actuator_models):
            raise ValueError('Invalid finite actuator catalog')
        if not self.candidate_speeds or any(not np.isfinite(s) or s<=0 or s>self.backup_speed for s in self.candidate_speeds):
            raise ValueError('Invalid nominal speeds')
        if self.retry_limit<0 or self.max_history<1 or self.max_refinement_rounds<0:
            raise ValueError('Invalid actual delay/retry/history')
        if not self.forecast_probes or any(n not in ('descent_mid','work_arrival','dwell_mid','dwell_end') for n in self.forecast_probes):
            raise ValueError('Unknown forecast probe')
        if (not self.schedule_wait_offsets or self.schedule_wait_offsets[0] != 0.
                or any(not np.isfinite(x) or x<0 for x in self.schedule_wait_offsets)
                or any(a>=b for a,b in zip(self.schedule_wait_offsets,self.schedule_wait_offsets[1:]))):
            raise ValueError('Schedule offsets require zero then strictly increasing finite waits')
        if any(not np.isfinite(v) or v<=0 for v in (self.schedule_clearance_penalty,self.schedule_completion_time_weight)):
            raise ValueError('Schedule weights must be positive finite')
        if self.max_capture_age_s is not None and (not np.isfinite(self.max_capture_age_s) or self.max_capture_age_s<=0):
            raise ValueError('Capture age limit must be positive finite or None')
        if any(not np.isfinite(x) or x<=0 for x in (self.monitor_deficit_weight,self.departure_grid_s)):
            raise ValueError('Invalid performance planning weight or grid')
        if any(not np.isfinite(x) or x<0 for x in (self.plan_switch_improvement,self.retry_min_margin_improvement)):
            raise ValueError('Invalid plan/retry hysteresis')
        if not isinstance(self.max_schedule_candidates,int) or self.max_schedule_candidates<1:
            raise ValueError('Candidate budget must be a positive integer')
        if any(len(p)!=2 or any(not np.isfinite(s) or s<=0 or s>self.backup_speed for s in p)
               for p in self.phase_speed_profiles):
            raise ValueError('Invalid phase speed profiles')
        if any(p[0] not in self.candidate_speeds for p in self.phase_speed_profiles):
            raise ValueError('Profile descent speed must be in candidate_speeds')


MODES = {
    'speed_fixed': dict(joint=False,adaptive=False,wait=False,slow=False,retry=False,lookahead=False),
    'speed_adaptive': dict(joint=False,adaptive=True,wait=False,slow=False,retry=False,lookahead=False),
    'joint_fixed': dict(joint=True,adaptive=False,wait=False,slow=False,retry=False,lookahead=False),
    'joint_adaptive': dict(joint=True,adaptive=True,wait=False,slow=False,retry=False,lookahead=False),
    'joint_wait_distance': dict(joint=True,adaptive=True,wait=True,slow=False,retry=False,lookahead=False),
    'joint_wait': dict(joint=True,adaptive=True,wait=True,slow=False,retry=False,lookahead=True),
    'joint_wait_slow': dict(joint=True,adaptive=True,wait=True,slow=True,retry=False,lookahead=True),
    'joint_wait_retry': dict(joint=True,adaptive=True,wait=True,slow=True,retry=True,lookahead=True),
    'joint_schedule_retry': dict(joint=True,adaptive=True,wait=True,slow=True,retry=True,lookahead=False,schedule=True),
}


def _bounds_on_cells(robot, knots, state, config):
    mid=(knots[:-1]+knots[1:])/2
    half=np.diff(knots)/2
    p,_,_=robot.state(mid)
    _,vl,_=robot.state(knots[:-1]);_,vr,_=robot.state(knots[1:])
    robot_speed=np.maximum(np.linalg.norm(vl,axis=1),np.linalg.norm(vr,axis=1))
    point=state.distance_lower(p,mid)
    # Use the tightest speed upper bound justified by arrived observation
    # history, while retaining the global declared envelope as a hard cap.
    # Acceleration expands the midpoint speed bound across each half-cell.
    obstacle_speed=np.minimum(config.obstacle_speed_bound,
        obstacle_speed_upper(state,mid)+config.obstacle_acceleration_bound*half)
    return point-(robot_speed+obstacle_speed)*half-config.radius


def continuous_bound(robot, begin, end, state, config, *, adaptive=True):
    if end <= begin+1e-12:
        return {'lower_margin':config.home_z-config.obstacle_z_bound-config.radius,
                'cells':0,'refined_cells':0,'refinement_rounds':0}
    count=max(1,int(math.ceil((end-begin)/config.coarse_step_s)))
    knots=np.unique(np.r_[np.linspace(begin,end,count+1),
        robot.knots[(robot.knots>begin)&(robot.knots<end)]])
    lower=_bounds_on_cells(robot,knots,state,config)
    refined=0;rounds=0
    if adaptive:
        for _ in range(config.max_refinement_rounds):
            ambiguous=(lower < config.required_margin)&(np.diff(knots)>config.fine_step_s+1e-12)
            if not np.any(ambiguous):break
            # Refine only cells that prevent approval. All untouched cells keep
            # their existing lower bounds; termination never relaxes a bound.
            mids=(knots[:-1]+knots[1:])/2
            refined+=int(ambiguous.sum());rounds+=1
            old_knots,old_lower=knots,lower
            knots=np.sort(np.r_[knots,mids[ambiguous]])
            new_mid=(knots[:-1]+knots[1:])/2
            parent=np.clip(np.searchsorted(old_knots,new_mid,side='right')-1,0,len(old_lower)-1)
            # The parent lower bound remains valid on each child even when
            # outer-set geometry has a different temporal derivative.
            lower=np.maximum(_bounds_on_cells(robot,knots,state,config),old_lower[parent])
    return {'lower_margin':float(lower.min()),'cells':len(lower),
            'refined_cells':refined,'refinement_rounds':rounds}


def guard_candidate(plan, now, state, config, *, adaptive=True):
    """Certify a nominal window plus every declared complete backup path.

    A decision made from state at t is released at t+B. The next inspection is
    t+B+I and may use another B seconds before its fallback command. Thus this
    guard checks nominal motion until t+2B+I+actuator_delay. A watchdog commands
    fallback at t+B on this call's overrun, inside the previous permission.
    """
    command_at=now+2*config.planning_budget_s+config.interval_s
    return guard_retreat_at(plan, now, state, config, command_at, adaptive=adaptive)


def guard_retreat_at(plan, now, state, config, command_at, *, adaptive=True):
    if not state.valid:
        return {'allowed':False,'lower_margin':None,'reason':state.reason,
                'actuator_bounds':[],'cells':0,'refined_cells':0,
                'catalog_evaluated':0,'catalog_total':len(config.actuator_models),'exhaustive':False}
    records=[]
    for delay,acceleration in config.actuator_models:
        applied=min(config.horizon,command_at+delay)
        try:
            backup,home=retreat_robot(plan,applied,horizon=config.horizon,
                home_z=config.home_z,amax=acceleration,vmax=config.backup_speed)
        except ValueError:
            return {'allowed':False,'lower_margin':None,'reason':'backup_exceeds_defined_horizon',
                    'actuator_bounds':records,'cells':sum(x['cells'] for x in records),
                    'refined_cells':sum(x['refined_cells'] for x in records),
                    'catalog_evaluated':len(records)+1,'catalog_total':len(config.actuator_models),
                    'exhaustive':len(records)+1==len(config.actuator_models)}
        val=continuous_bound(backup,now,max(now,home),state,config,adaptive=adaptive)
        records.append({'delay':float(delay),'amax':float(acceleration),
                        'applied_at':float(applied),'home_at':float(home),**val})
        if config.early_reject_catalog and val['lower_margin']<config.required_margin:
            return {'allowed':False,'lower_margin':float(val['lower_margin']),
                    'reason':'clearance_bound','actuator_bounds':records,
                    'cells':sum(x['cells'] for x in records),
                    'refined_cells':sum(x['refined_cells'] for x in records),
                    'catalog_evaluated':len(records),'catalog_total':len(config.actuator_models),
                    'exhaustive':len(records)==len(config.actuator_models),
                    'lower_margin_scope':'decisive_checked_model_not_catalog_minimum'}
    lower=min(x['lower_margin'] for x in records)
    return {'allowed':bool(lower>=config.required_margin),'lower_margin':float(lower),
            'reason':'approved' if lower>=config.required_margin else 'clearance_bound',
            'actuator_bounds':records,'cells':sum(x['cells'] for x in records),
            'refined_cells':sum(x['refined_cells'] for x in records),
            'catalog_evaluated':len(records),'catalog_total':len(config.actuator_models),
            'exhaustive':True,'lower_margin_scope':'minimum_over_declared_catalog'}


def _splice(prefix, future, join):
    if join<=prefix.knots[0]+1e-12:return future
    p=prefix.prefix(join)
    k=np.r_[join,future.knots[future.knots>join+1e-10]]
    pp,vv,_=future.state(k)
    _,_,aa=future.state(k[:-1])
    return PiecewiseTrajectory(np.r_[p.knots,k[1:]],np.vstack((p.positions,pp[1:])),
        np.vstack((p.velocities,vv[1:])),np.vstack((p.accelerations,aa)))


def _extend_linear(trajectory, end):
    if trajectory.knots[-1]>=end-1e-12:return trajectory
    t=trajectory.knots[-1];p,v,_=trajectory.state(t)
    tail=PiecewiseTrajectory.from_accelerations([t,end],p,v,[[0,0,0]])
    return PiecewiseTrajectory(np.r_[trajectory.knots,end],
        np.vstack((trajectory.positions,tail.positions[-1])),
        np.vstack((trajectory.velocities,tail.velocities[-1])),
        np.vstack((trajectory.accelerations,[[0,0,0]])))


def _actual_retreat(plan, command_at, config):
    applied=command_at+config.actual_control_delay_s
    horizon=max(config.horizon,applied+.001)
    p=_extend_linear(plan,horizon)
    while True:
        try:
            tr,home=retreat_robot(p,applied,horizon=horizon,home_z=config.home_z,
                amax=config.actual_retreat_amax,vmax=config.backup_speed)
            return tr,float(applied),float(home)
        except ValueError as e:
            if 'does not fit' not in str(e):raise
            horizon+=1.
            if horizon>30.:raise ValueError('Actual retreat cannot be evaluated within 30 seconds') from e
            p=_extend_linear(plan,horizon)


def _forecast_margin(plan, state, begin, end, config):
    if not state.valid:return -math.inf
    ts=np.linspace(begin,end,max(3,int(math.ceil((end-begin)/.04))+1))
    return float((np.linalg.norm(plan.position(ts)-state.forecast(ts),axis=1)-config.radius).min())


def _forecast_monitor_margin(plan,state,start,dwell,speed,config):
    """Utility-only prediction of future monitor feasibility.

    Hypothetical packets retain the CURRENT observed age and absolute error.
    Their positions follow the current velocity-center forecast. They never
    enter the actual observation bank/state or authorize execution. No claim
    is made that the future stream will actually match these imputed packets.
    """
    if not state.valid:return -math.inf,[]
    down=motion_duration(config.home_z,config.nominal_amax,speed)
    at={'descent_mid':start+.55*down,'work_arrival':start+down,
        'dwell_mid':start+down+.5*dwell,'dwell_end':start+down+dwell}
    age=state.now-state.latest.captured_at
    records=[]
    for name in config.forecast_probes:
        t=at[name];capture=t-age
        center=state.forecast([capture])[0]
        packet=Observation('utility-forecast-only',capture,t,center,state.latest.error_radius)
        predicted=build_state([packet],t,speed_bound=config.obstacle_speed_bound,
            acceleration_bound=config.obstacle_acceleration_bound,slab_bound=config.obstacle_z_bound,
            joint=False)
        answer=guard_candidate(plan,t,predicted,config,adaptive=False)
        margin=-math.inf if answer['lower_margin'] is None else answer['lower_margin']
        records.append({'phase':name,'at':float(t),'hypothetical_capture_at':float(capture),
            'retained_observation_age':float(age),'retained_error_radius':state.latest.error_radius,
            'predicted_monitor_margin':float(margin),'scope':'utility_only_not_actual_evidence'})
    return min(x['predicted_monitor_margin'] for x in records),records


def _rank_schedules(state, now, dwell, speeds, config):
    """Compare immediate slow starts with future fast starts on one utility scale.

    These are mean-trajectory forecasts from arrived history, never safety
    bounds or future measurements. The same nominal path is evaluated over
    its whole intended task. No speed-only/nonadaptive monitor hard veto is
    applied. Every actual start still needs the ordinary joint adaptive guard.
    Receding-horizon waiting is at protected home and is re-evaluated after one
    normal wait step. A constant safe forecast prefers the earliest finish.
    """
    if not state.valid:
        return []
    options=[]
    for wait in config.schedule_wait_offsets:
        release=now+config.planning_budget_s+wait
        for speed in speeds:
            end=release+2*motion_duration(config.home_z,config.nominal_amax,speed)+dwell
            if end>config.task_deadline+1e-10:
                continue
            plan=nominal_robot(release,dwell,config.horizon,config.home_z,config.nominal_amax,speed)
            margin=_forecast_margin(plan,state,release,end,config)
            utility_cost=(config.schedule_clearance_penalty*max(0.,config.forecast_margin-margin)
                          +config.schedule_completion_time_weight*(end-now))
            options.append({'wait_s':float(wait),'release_at':float(release),'end_at':float(end),
                'speed':float(speed),'predicted_distance_margin':float(margin),
                'utility_cost':float(utility_cost),'utility_scope':'causal_mean_heuristic_not_safety_bound',
                'nominal_plan':plan})
    return sorted(options,key=lambda x:(x['utility_cost'],x['end_at'],-x['speed'],x['wait_s']))


def evaluate_episode(episode, query_index=0, config=ControllerConfig(), mode='joint_adaptive',
                     start_override=None, observations_override=None, compute_times_override=None,
                     rejection_observer=None, actuator_episode=None):
    """Causal rollout, then score against truth. No fitting or oracle selection.

    Waiting/retry takes place only at protected home. Retry restarts the complete
    dwell task; it does not pretend partially completed work has been preserved.
    The caller controls plant parameters; domain and case are never inspected.
    With enforce_compute_budget=False, the rollout is conditional on the fixed
    reserved compute-time model. Measured overruns remain feasibility evidence,
    not a claim that those real computations completed before the modeled time.
    A recorded sequence may replace elapsed times for exact watchdog replay.
    The optional diagnostic observer receives actual rejections in reserved-time
    replays. Its return value is ignored and its work is included in raw timing.
    """
    if rejection_observer is not None and config.enforce_compute_budget:
        raise ValueError('Rejection observation requires a reserved-time replay')
    if mode not in MODES:raise ValueError('Unknown controller mode '+mode)
    if actuator_episode is not None and (mode != 'joint_schedule_retry' or config.enforce_compute_budget):
        raise ValueError('Episode qualification requires the reserved-time G2 schedule runner')
    if query_index not in (0,1,2):raise ValueError('Unknown query index')
    if actuator_episode is not None:
        from .feasibility_v12 import CATALOG, obs_global
        global_packets=obs_global(episode,query_index)
        if observations_override is None:
            observations_override=global_packets
        else:
            observations_override=tuple(observations_override)
            radii={(o.capture_id,o.captured_at,o.available_at):o.error_radius for o in global_packets}
            if any(not math.isfinite(o.error_radius) or
                   o.error_radius < radii.get((o.capture_id,o.captured_at,o.available_at),math.inf)
                   for o in observations_override):
                raise ValueError('Actuator fixture requires full sensor inflation')
        actuator_episode.begin(f"fixture/{episode.seed}/{query_index}/{actuator_episode.arm}",config)
        config=replace(config,actuator_models=CATALOG)
    settings=MODES[mode]
    observations=tuple(episode.observations_for_action(query_index) if observations_override is None else observations_override)
    start=float(episode.query_starts[query_index] if start_override is None else start_override)
    dwell=float(episode.dwell)
    if start<0 or start>config.horizon:raise ValueError('Start outside defined horizon')
    robot=PiecewiseTrajectory.stationary(0.,config.horizon,[0,0,config.home_z])
    trace=[];used=set();compute_times=[];watchdogs=0;started=False;aborted=False
    abort_at=None;applied_at=None;home_at=None;first_warning=None;trigger=None
    completed=False;attempts=0;retries=0;waiting=0.;task_end=None;actual_start=None
    initial_nominal=None;plan=None;active=False;now=start;selected_speed=config.candidate_speeds[0]
    recorded_times=None if compute_times_override is None else iter(compute_times_override)
    raw_compute_times=[]
    first_abort_reason=None;first_abort_at=None;first_applied_at=None;last_search_reason=None
    attempt_records=[];active_attempt=None
    pending_departure=None;retry_reference=None;selected_opportunity=None
    plan_retentions=0;plan_revisions=0;conditional_retry_rejections=0
    stage_seconds={'state':0.,'schedule':0.,'guard':0.}
    enhanced_planner=bool(config.enable_monitor_utility or config.enable_departure_windows or
        config.retain_departure_plan or config.conditional_retry or config.phase_speed_profiles)
    builder_options=dict(enable_cache=config.enable_cache,
        speed_bound=config.obstacle_speed_bound,acceleration_bound=config.obstacle_acceleration_bound,
        slab_bound=config.obstacle_z_bound,joint=settings['joint'],
        shared_map=config.shared_map,max_history=config.max_history)
    builder=StateBuilder(observations,**builder_options)
    audit_builder=StateBuilder(observations,**builder_options) if actuator_episode is not None else None

    def elapsed_time(begin):
        raw=perf_counter()-begin
        raw_compute_times.append(float(raw))
        value=raw if recorded_times is None else float(next(recorded_times))
        if not np.isfinite(value) or value<0:raise ValueError('Invalid recorded compute time')
        return value

    def state_at(t,source=builder):
        begin=perf_counter()
        state=source.at(t)
        if state.valid and config.max_capture_age_s is not None and t-state.latest.captured_at>config.max_capture_age_s+1e-12:
            state=replace(state,valid=False,reason='latest_stale')
        if state.valid and config.require_motion_consistency:
            valid,reason=observed_motion_consistency(state,config.shared_map)
            if not valid:state=replace(state,valid=False,reason=reason)
        if state.valid and config.geometry_tightening:
            state=tighten_state(state,blocking_distance=config.radius+config.required_margin+
                (config.backup_speed+config.obstacle_speed_bound)*config.coarse_step_s/2)
        stage_seconds['state']+=perf_counter()-begin
        return state

    def actual_guard(candidate,t,state):
        begin=perf_counter()
        if actuator_episode is None:
            answer=guard_candidate(candidate,t,state,config,adaptive=settings['adaptive'])
        else:
            stage='monitor' if active else 'retry_start' if attempts else 'start'
            answer=actuator_episode.guard(stage,candidate,t,state,config)
        stage_seconds['guard']+=perf_counter()-begin
        if rejection_observer is not None and not answer['allowed']:
            rejection_observer('monitor' if active else 'start', candidate, t, state, answer)
        return answer

    def record(t,state,answer,elapsed,stage,extra=None):
        nonlocal watchdogs
        over_budget=bool(elapsed>config.planning_budget_s)
        over=bool(config.enforce_compute_budget and over_budget)
        watchdogs+=int(over);compute_times.append(float(elapsed))
        for packet in state.packets:used.add(packet.observation.capture_id)
        latest=state.latest
        item={'at':float(t),'released_at':float(t+config.planning_budget_s),
            'result_available_at':float(t+elapsed),'result_discarded':over,
            'stage':stage,'compute_s':float(elapsed),'compute_reserved_s':config.planning_budget_s,
            'compute_overrun':over_budget,'watchdog_triggered':over,
            'capture_id':None if latest is None else latest.capture_id,
            'captured_at':None if latest is None else latest.captured_at,
            'available_at':None if latest is None else latest.available_at,
            'used_capture_ids':[p.observation.capture_id for p in state.packets],
            'map_versions':[p.map_version for p in state.packets],
            'velocity_balls':len(state.velocity_balls),
            'smallest_velocity_radius':min((v.radius for v in state.velocity_balls),default=None),**answer}
        item['attempt_index']=attempts+1 if stage=='start' else attempts
        item['attempt_committed']=stage=='monitor'
        item['state_valid']=bool(state.valid)
        item['state_reason']=state.reason
        if extra:item.update(extra)
        if config.record_state:
            item['state_packets']=[{'capture_id':p.observation.capture_id,
                'captured_at':p.observation.captured_at,'available_at':p.observation.available_at,
                'position':p.observation.position.tolist(),'error_radius':p.observation.error_radius,
                'map_version':p.map_version,'map_influence':p.map_influence.tolist(),
                'residual_radius':p.residual_radius} for p in state.packets]
        trace.append(item)
        return over

    while now<config.task_deadline-1e-10:
        if not active:
            speeds=config.candidate_speeds if settings['slow'] else config.candidate_speeds[:1]
            feasible=[];candidate_diagnostics=[]
            begin_compute=perf_counter();state=state_at(now)
            release=now+config.planning_budget_s
            schedule_wait=False
            selected_option=None
            if settings.get('schedule',False):
                rank_begin=perf_counter()
                options=(rank_schedules(state,now,dwell,speeds,config,pending_departure)
                         if enhanced_planner else _rank_schedules(state,now,dwell,speeds,config))
                stage_seconds['schedule']+=perf_counter()-rank_begin
                if not state.valid:pending_departure=None
                for option in options:
                    diagnostic={k:v for k,v in option.items() if k!='nominal_plan'}
                    diagnostic.setdefault('predicted_monitor_margin',None)
                    diagnostic.setdefault('forecast_probes',[])
                    candidate_diagnostics.append(diagnostic)
                    if config.conditional_retry and retry_reference is not None and not retry_improved(option,state,retry_reference,config):
                        diagnostic['screen']='retry_opportunity_not_improved'
                        diagnostic['retry_reference']=dict(retry_reference)
                        diagnostic['opportunity_score']=opportunity_score(option)
                        conditional_retry_rejections+=1
                        continue
                    if option['wait_s']>1e-10:
                        diagnostic['screen']='utility_wait_selected'
                        selected_option=option
                        if config.retain_departure_plan:
                            fresh_target={'release_at':option['release_at'],
                                'profile':option.get('profile',(option['speed'],option['speed']))}
                            if pending_departure is not None:
                                retained=(abs(fresh_target['release_at']-pending_departure['release_at'])<1e-9
                                          and fresh_target['profile']==pending_departure['profile'])
                                plan_retentions+=int(retained);plan_revisions+=int(not retained)
                            pending_departure=fresh_target
                        schedule_wait=True
                        break
                    candidate=_splice(robot,option['nominal_plan'],release)
                    answer=actual_guard(candidate,now,state)
                    diagnostic['screen']='actual_guard_pass' if answer['allowed'] else 'actual_guard_reject'
                    if answer['allowed']:
                        selected_option=option
                        feasible.append((option['speed'],option['end_at'],candidate,answer,
                                         option['predicted_distance_margin'],option.get('predicted_monitor_margin')))
                        break
                    # A rejected actual guard always revokes the retained plan.
                    # Hysteresis affects utility ranking only, never permission.
                    pending_departure=None
                    if answer['reason']=='PERMIT_INVALIDATED':
                        break  # Release time has passed. A new candidate requires a fresh inspection.
            else:
                for speed in speeds:
                    end=release+2*motion_duration(config.home_z,config.nominal_amax,speed)+dwell
                    if end>config.task_deadline+1e-10:continue
                    nominal=nominal_robot(release,dwell,config.horizon,config.home_z,config.nominal_amax,speed)
                    candidate=_splice(robot,nominal,release)
                    prediction=_forecast_margin(candidate,state,release,end,config)
                    diagnostic={'speed':float(speed),'predicted_distance_margin':float(prediction),
                                'predicted_monitor_margin':None,'forecast_probes':[]}
                    candidate_diagnostics.append(diagnostic)
                    if settings['wait'] and prediction<config.forecast_margin:
                        diagnostic['screen']='distance_reject';continue
                    monitor_prediction=None;probes=[]
                    if settings['lookahead']:
                        monitor_prediction,probes=_forecast_monitor_margin(candidate,state,release,dwell,speed,config)
                        diagnostic.update({'predicted_monitor_margin':float(monitor_prediction),'forecast_probes':probes})
                        if monitor_prediction<config.forecast_monitor_margin:
                            diagnostic['screen']='monitor_forecast_reject';continue
                    answer=actual_guard(candidate,now,state)
                    diagnostic['screen']='actual_guard_pass' if answer['allowed'] else 'actual_guard_reject'
                    if answer['allowed']:
                        feasible.append((speed,end,candidate,answer,prediction,monitor_prediction))
            if not feasible and actuator_episode is not None:
                actuator_episode.checkpoint('retry_wait' if attempts else 'home_wait',robot,
                    release,state_at(release,audit_builder),config)
            elapsed=elapsed_time(begin_compute)
            if feasible:
                # Fastest feasible candidate is the explicit non-learned rule.
                speed,end,candidate,answer,prediction,monitor_prediction=max(feasible,key=lambda x:x[0])
                over=record(now,state,answer,elapsed,'start',{'predicted_margin':prediction,
                    'predicted_monitor_margin':monitor_prediction,'candidate_diagnostics':candidate_diagnostics,
                    'candidate_speed':speed,'attempt_start':release,'attempt_end':end})
                if not over:
                    last_search_reason='start_approved'
                    trace[-1]['attempt_committed']=True
                    plan=robot=candidate;active=True;started=True;attempts+=1
                    pending_departure=None
                    selected_opportunity=(opportunity_score(selected_option) if selected_option is not None
                                          else float(prediction))
                    actual_start=release if actual_start is None else actual_start
                    selected_speed=speed;task_end=end
                    active_attempt={'attempt_index':attempts,'started_at':float(release),
                        'planned_end_at':float(end),'speed':float(speed),'end_reason':None,
                        'return_speed':float(selected_option.get('return_speed',speed) if selected_option is not None else speed),
                        'opportunity_score_at_start':selected_opportunity,
                        'abort_command_at':None,'abort_applied_at':None,'returned_home_at':None}
                    attempt_records.append(active_attempt)
                    if initial_nominal is None:initial_nominal=candidate
                    now=release+config.interval_s
                    continue
                trigger='compute_deadline_watchdog'
                last_search_reason=trigger
            else:
                reason=(state.reason if not state.valid else 'scheduled_wait' if schedule_wait else 'no_feasible_start')
                answer={'allowed':False,'lower_margin':None,'reason':reason,
                        'actuator_bounds':[],'cells':0,'refined_cells':0}
                record(now,state,answer,elapsed,'home_wait',{'candidate_diagnostics':candidate_diagnostics})
                if pending_departure is not None:trace[-1]['pending_departure']=dict(pending_departure)
                trigger=reason
                last_search_reason=reason
            if not settings['wait']:break
            fastest=max(speeds)
            remaining=(minimum_duration(speeds,dwell,config) if enhanced_planner else
                       2*motion_duration(config.home_z,config.nominal_amax,fastest)+dwell)
            charged=max(config.planning_budget_s,elapsed) if config.enforce_compute_budget else config.planning_budget_s
            step=charged+config.wait_step_s
            if config.retain_departure_plan and pending_departure is not None:
                # Schedule an inspection that can release exactly at the chosen
                # absolute target. Measured overruns still charge actual time.
                until=pending_departure['release_at']-config.planning_budget_s-now
                if until>1e-10:step=max(charged,min(step,until))
            # Keep the original waiting stop rule for score-only ablations.
            # The next candidate still has to fit its release budget and the
            # complete task before it can be considered for actual approval.
            if now+step+remaining>config.task_deadline:break
            waiting+=step;now+=step
            continue

        if now>=task_end-1e-10:
            if active_attempt is not None:active_attempt['end_reason']='completed'
            completed=True;active=False;break
        begin_compute=perf_counter();state=state_at(now)
        answer=actual_guard(plan,now,state)
        elapsed=elapsed_time(begin_compute)
        over=record(now,state,answer,elapsed,'monitor',{'candidate_speed':selected_speed,
            'attempt_start':active_attempt['started_at'],
            'attempt_end':task_end})
        if answer['allowed'] and not over:
            now+=config.planning_budget_s+config.interval_s
            continue
        aborted=True;abort_at=float(now+config.planning_budget_s)
        if first_warning is None:first_warning=now
        trigger='compute_deadline_watchdog' if over else answer['reason']
        if first_abort_reason is None:
            first_abort_reason=trigger;first_abort_at=abort_at
        if actuator_episode is not None:
            actuator_episode.checkpoint('retreat',plan,abort_at,state_at(abort_at,audit_builder),config)
        robot,applied_at,home_at=_actual_retreat(plan,abort_at,config)
        if first_applied_at is None:first_applied_at=applied_at
        active_attempt.update(end_reason=trigger,abort_command_at=float(abort_at),
            abort_applied_at=float(applied_at),returned_home_at=float(home_at))
        active=False
        if config.conditional_retry:
            retry_reference={'captured_at':float(state.latest.captured_at) if state.latest is not None else float(now),
                             'score':float(selected_opportunity) if selected_opportunity is not None else -math.inf}
        if settings['retry'] and retries<config.retry_limit and home_at<config.task_deadline:
            remaining=(minimum_duration(config.candidate_speeds,dwell,config) if enhanced_planner else
                       2*motion_duration(config.home_z,config.nominal_amax,max(config.candidate_speeds))+dwell)
            worker_ready=max(home_at,now+elapsed) if config.enforce_compute_budget else home_at
            fits=worker_ready+config.planning_budget_s+remaining<=config.task_deadline
            if actuator_episode is not None:
                actuator_episode.checkpoint('retry',robot,home_at,state_at(home_at,audit_builder),config,
                                            entered=bool(fits))
            if fits:
                waiting+=max(0.,worker_ready-home_at)
                retries+=1;now=worker_ready;continue
        break
    if active and task_end is not None and task_end<=config.task_deadline+1e-10:
        # The last permission covered the next inspection and backup; reaching
        # task_end before that inspection completes the already-approved path.
        completed=True
        if active_attempt is not None:active_attempt['end_reason']='completed'

    eval_end=max(config.horizon,float(robot.knots[-1]))
    obstacle=episode.obstacle
    extended=eval_end>obstacle.knots[-1]+1e-10
    if extended:obstacle=_extend_linear(obstacle,eval_end)
    robot=_extend_linear(robot,eval_end)
    score=continuous_clearance(robot,obstacle,0.,eval_end,config.radius)
    outcome='failed' if score['failed'] else ('completed' if completed else ('safe_abort' if started else 'deferred'))
    if initial_nominal is None:
        nominal_score={'failed':None,'first_violation':None}
    else:
        nominal_score=continuous_clearance(initial_nominal,episode.obstacle,0.,config.horizon,config.radius)
    if recorded_times is not None:
        try:next(recorded_times)
        except StopIteration:pass
        else:raise ValueError('Recorded compute trace has unused decisions')
    result={'policy':mode,'outcome':outcome,'started':bool(started),'aborted':bool(aborted),
        'abort_at':abort_at,'applied_at':applied_at,'returned_home_at':home_at,
        'first_warning':first_warning,'task_end':task_end,'actual_start':actual_start,
        'guard_checks':len(trace),'observations_used':len(used),'distinct_used_capture_ids':sorted(used),
        'monitor_checks':sum(t['stage']=='monitor' for t in trace),'trigger_reason':trigger,
        'declared_actuator_models':[list(x) for x in config.actuator_models],
        'actual_control_delay_s':config.actual_control_delay_s,'actual_retreat_amax':config.actual_retreat_amax,
        'actual_actuator_in_catalog':any(abs(d-config.actual_control_delay_s)<1e-12 and abs(a-config.actual_retreat_amax)<1e-12 for d,a in config.actuator_models),
        'planned_speed':selected_speed,'backup_speed':config.backup_speed,
        'attempts':attempts,'retries':retries,'home_wait_s':waiting,'deadline':config.task_deadline,
        'retry_search_entries':retries,'actual_reapproaches':max(0,attempts-1),
        'first_abort_reason':first_abort_reason,'first_abort_at':first_abort_at,
        'first_abort_applied_at':first_applied_at,'last_search_reason':last_search_reason,
        'attempt_records':attempt_records,'state_cache_counts':dict(builder.counts),
        'planning_stage_seconds':stage_seconds,'retained_departure_decisions':plan_retentions,
        'departure_plan_revisions':plan_revisions,'conditional_retry_candidate_rejections':conditional_retry_rejections,
        'nominal_failed':nominal_score['failed'],'nominal_first_violation':nominal_score['first_violation'],
        'warning_lead_s':None if first_warning is None or nominal_score['first_violation'] is None else nominal_score['first_violation']-first_warning,
        'compute_times_s':compute_times,'compute_seconds_sum':sum(compute_times),
        'reserved_compute_seconds':len(trace)*config.planning_budget_s,'compute_watchdogs':watchdogs,
        'measured_over_budget_events':sum(x>config.planning_budget_s for x in compute_times),
        'charged_compute_seconds':sum(max(config.planning_budget_s,x) if config.enforce_compute_budget else config.planning_budget_s for x in compute_times),
        'timing_mode':'measured_watchdog' if config.enforce_compute_budget else 'conditional_reserved_compute_model',
        'compute_seconds_source':'measured' if recorded_times is None else 'recorded_replay',
        'raw_compute_times_s':raw_compute_times,
        'evaluation_end':eval_end,'post_horizon_constant_velocity_extension':extended,
        'state_bound_scope':'declared synthetic map influences, sensor support, speed and acceleration; no real SLAM coverage claim',
        'actuator_scope':'finite catalog only; no continuous interval interpolation guarantee',
        'nominal_counterfactual_scope':'first started attempt without intervention; not an oracle over retries',
        'watchdog_scope':'modeled independent decision deadline watchdog; not measured hardware',
        'trace':trace,'robot_trajectory':robot,**score}
    if actuator_episode is not None:
        result['actuator_audit']=actuator_episode.summary(config.actual_control_delay_s,config.actual_retreat_amax)
    return result
