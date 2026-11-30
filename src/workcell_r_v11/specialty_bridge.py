"""Separate one-decision specialty integration; excluded from the main study.

Health predictions influence forecast utility only. Physical configurations
and the complete actuator catalog stay unchanged. Directional geometry can
strengthen a center-distance bound only with an explicit same-center binding,
independent physical support, valid frame/time evidence, and zero body extent.
No original PHT/ABC model or robot hardware is executed by this module.
"""
from __future__ import annotations
from dataclasses import dataclass, fields, replace, asdict
from enum import Enum
import hashlib
import json
from pathlib import Path
from time import perf_counter
import numpy as np

from workcell_r_v08.runtime import Observation
from workcell_r_v10.state_bounds import StateBounds,build_state,observed_motion_consistency
from workcell_r_v10.contracts import TaskFrameTransform
from .controller import ControllerConfig,guard_candidate
from .planning import rank_schedules
from .state_bounds import TightenedStateBounds,tighten_state
from .specialty import (BrakeMeasurement,HealthContext,HealthUtilitySurrogate,
    DirectionalSupportAttestation,DirectionalOccupancy,resolve_directional_occupancy)


class GeometryRole(str,Enum):
    OBSTACLE_CENTER='obstacle_center'
    OCCUPIED_BODY='occupied_body'


def _plain(v):
    if isinstance(v,dict):return {str(k):_plain(x) for k,x in v.items()}
    if isinstance(v,(tuple,list)):return [_plain(x) for x in v]
    if isinstance(v,np.ndarray):return v.tolist()
    if isinstance(v,(np.integer,np.bool_)):return v.item()
    if isinstance(v,Enum):return v.value
    if isinstance(v,(float,np.floating)):return float(v) if np.isfinite(v) else None
    return v


def state_support_fingerprint(state):
    record={'now':state.now,'speed_bound':state.speed_bound,'acceleration_bound':state.acceleration_bound,
        'slab_bound':state.slab_bound,'valid':state.valid,'reason':state.reason,
        'geometry_role':GeometryRole.OBSTACLE_CENTER.value,
        'packets':[{'capture_id':p.observation.capture_id,'captured_at':p.observation.captured_at,
            'available_at':p.observation.available_at,'position':p.observation.position,
            'error_radius':p.observation.error_radius,'map_version':p.map_version,
            'map_influence':p.map_influence,'residual_radius':p.residual_radius} for p in state.packets],
        'velocity_balls':[asdict(v) for v in state.velocity_balls]}
    return hashlib.sha256(json.dumps(_plain(record),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class StateTargetBinding:
    """External correspondence assertion; structure checks do not prove it."""
    state_fingerprint: str
    object_id: str
    task_frame: str
    model_id: str
    map_id: str
    map_revision: int
    issued_at: float
    valid_until: float
    evidence_id: str
    evidence_kind: str
    role: GeometryRole=GeometryRole.OBSTACLE_CENTER

    def __post_init__(self):
        if (not all((self.state_fingerprint,self.object_id,self.task_frame,self.model_id,
                     self.map_id,self.evidence_id)) or not isinstance(self.role,GeometryRole)
                or self.evidence_kind not in ('measured_external','synthetic_fixture')
                or not isinstance(self.map_revision,int) or self.map_revision<0
                or not np.isfinite([self.issued_at,self.valid_until]).all()
                or self.valid_until<self.issued_at):
            raise ValueError('Invalid same-center binding contract')


@dataclass(frozen=True)
class DirectionalCenterRequest:
    center: np.ndarray
    extent_half_sizes: np.ndarray
    extent_axes: np.ndarray
    depth_axis: np.ndarray
    depth_error_bound: float
    calibration: dict
    transform: TaskFrameTransform
    model_id: str
    source_frame: str
    map_id: str
    map_revision: int
    captured_at: float
    available_at: float
    speed_bound: float
    physical_attestation: DirectionalSupportAttestation|None=None
    binding: StateTargetBinding|None=None
    role: GeometryRole=GeometryRole.OBSTACLE_CENTER


@dataclass(frozen=True)
class DirectionallyBoundCenterState(StateBounds):
    base_state: StateBounds|None=None
    center_support: DirectionalOccupancy|None=None

    def distance_lower(self,positions,times):
        old=self.base_state.distance_lower(positions,times)
        t=np.atleast_1d(np.asarray(times,float));p=np.atleast_2d(np.asarray(positions,float))
        supported=(t>=self.center_support.available_at)&(t<=self.center_support.valid_until)&np.isfinite(old)
        answer=old.copy()
        if supported.any():
            other=self.center_support.distance_lower(p[supported],t[supported])
            answer[supported]=np.maximum(old[supported],other)
        # A -infinity rejection from the original state must stay rejected.
        return answer


def attach_directional_center(state,request,physical_config,*,allow_synthetic=False):
    receipt={'applied':False,'reason':'no_directional_request','role':GeometryRole.OBSTACLE_CENTER.value,
        'physical_support_proved_by_code':False,'same_object_binding_proved_by_code':False}
    if request is None:return state,receipt
    if not isinstance(request,DirectionalCenterRequest):raise TypeError('Typed directional request required')
    if (request.role is not GeometryRole.OBSTACLE_CENTER
            or np.asarray(request.extent_half_sizes).shape!=(3,)
            or np.any(np.asarray(request.extent_half_sizes,float)!=0.)):
        receipt['reason']='center_body_role_mismatch';return state,receipt
    binding=request.binding
    if not isinstance(binding,StateTargetBinding):
        receipt['reason']='missing_same_center_binding';return state,receipt
    if (binding.role is not GeometryRole.OBSTACLE_CENTER
            or binding.state_fingerprint!=state_support_fingerprint(state)
            or binding.task_frame!=request.transform.task_frame or binding.model_id!=request.model_id
            or str(binding.map_id)!=str(request.map_id) or binding.map_revision!=request.map_revision
            or binding.issued_at>state.now or binding.valid_until<physical_config.horizon):
        receipt['reason']='same_center_binding_mismatch_or_expiry';return state,receipt
    if binding.evidence_kind!='measured_external' and not allow_synthetic:
        receipt['reason']='synthetic_binding_not_deployment_evidence';return state,receipt
    if (not state.valid or not np.isfinite(request.speed_bound) or request.speed_bound<0
            or request.speed_bound>physical_config.obstacle_speed_bound
            or abs(state.speed_bound-physical_config.obstacle_speed_bound)>1e-12):
        receipt['reason']='state_or_motion_support_mismatch';return state,receipt
    resolved=resolve_directional_occupancy(request.center,request.extent_half_sizes,
        request.extent_axes,request.depth_axis,request.depth_error_bound,request.calibration,
        request.transform,model_id=request.model_id,source_frame=request.source_frame,
        map_id=request.map_id,map_revision=request.map_revision,captured_at=request.captured_at,
        available_at=request.available_at,now=state.now,required_until=physical_config.horizon,
        speed_bound=request.speed_bound,physical_attestation=request.physical_attestation,
        max_age=.2 if physical_config.max_capture_age_s is None else physical_config.max_capture_age_s,
        allow_synthetic=allow_synthetic)
    receipt['reason']=resolved['reason']
    if not resolved['accepted']:return state,receipt
    occupancy=resolved['occupancy']
    # A common current point is a sufficient nonempty-intersection check. If
    # the corrected center itself is not a witness, retain the original state.
    c,r=state.centers_radii([state.now]);w=occupancy.center
    tol=256*np.finfo(float).eps*(1+np.max(np.abs(c))+np.max(r)+np.linalg.norm(w))
    if not ((np.linalg.norm(c[:,0]-w,axis=1)<=r[:,0]-tol).all()
            and abs(w[2])<=state.slab_bound-tol):
        receipt['reason']='same_center_support_intersection_unverified';return state,receipt
    values={f.name:getattr(state,f.name) for f in fields(StateBounds)}
    wrapped=DirectionallyBoundCenterState(**values,base_state=state,center_support=occupancy)
    receipt.update(applied=True,reason='independently_attested_same_center_support',
        binding_evidence_id=binding.evidence_id,physical_evidence_id=occupancy.evidence_id,
        object_id=binding.object_id,task_frame=occupancy.task_frame,
        base_state_fingerprint=binding.state_fingerprint,
        zero_object_extent_required=True,valid_through=physical_config.horizon)
    return wrapped,receipt


def _checked_physical_state(state,now,config):
    if abs(state.now-now)>1e-12:raise ValueError('State timestamp must match this decision')
    if state.valid and any(p.observation.available_at>now+1e-12 for p in state.packets):
        raise ValueError('Unavailable observation reached the decision state')
    if state.valid and config.max_capture_age_s is not None and now-state.latest.captured_at>config.max_capture_age_s+1e-12:
        state=replace(state,valid=False,reason='latest_stale')
    if state.valid and config.require_motion_consistency:
        good,reason=observed_motion_consistency(state,config.shared_map)
        if not good:state=replace(state,valid=False,reason=reason)
    if state.valid and config.geometry_tightening and not isinstance(state,TightenedStateBounds):
        state=tighten_state(state,blocking_distance=config.radius+config.required_margin+
            (config.backup_speed+config.obstacle_speed_bound)*config.coarse_step_s/2)
    return state


def guard_one_candidate(plan,now,state,physical_config,*,directional_request=None,allow_synthetic=False):
    """Call the exact physical guard; health hints cannot enter this function."""
    state=_checked_physical_state(state,now,physical_config)
    wrapped,directional=attach_directional_center(state,directional_request,physical_config,
        allow_synthetic=allow_synthetic)
    answer=guard_candidate(plan,now,wrapped,physical_config,adaptive=True)
    evaluated=[(row['delay'],row['amax']) for row in answer['actuator_bounds']]
    complete=evaluated==list(physical_config.actuator_models)
    if answer['allowed'] and not complete:raise AssertionError('Approval omitted a physical catalog model')
    return {'guard':answer,'directional':directional,'physical_actuator_models':list(physical_config.actuator_models),
        'all_declared_models_evaluated':complete,'guard_config_unchanged':True}


def plan_one_decision(state,now,dwell,physical_config,*,health_model=None,health_records=(),
        health_context=None,directional_request=None,allow_synthetic=False):
    """Concrete protected-home ranking and guarded-start decision, no actuation.

    A returned start permission covers only the frozen guard's next supervision
    window. The caller must still execute its ongoing watchdog/monitor cycle.
    This is a separately tested integration, not the main-study rollout policy.
    """
    begin=perf_counter();fingerprint=json.dumps(_plain(asdict(physical_config)),sort_keys=True)
    physical_state=_checked_physical_state(state,now,physical_config)
    forecast_config=physical_config;health=None
    if health_model is not None:
        if not isinstance(health_model,HealthUtilitySurrogate) or not isinstance(health_context,HealthContext):
            raise TypeError('Typed health model and current context required')
        if abs(health_context.now-now)>1e-12:raise ValueError('Health context must be current')
        health=health_model.predict(health_records,health_context)
        # Only _backup_samples/monitor_utility consume this replacement. The
        # nominal trajectory's acceleration, speed caps, dwell, home and clock
        # are identical to the physical configuration.
        forecast_config=replace(physical_config,actuator_models=((health['predicted_delay_s'],
            health['predicted_mean_deceleration_m_s2']),))
    ranked=rank_schedules(physical_state,now,dwell,physical_config.candidate_speeds,forecast_config)
    checked=[];selected=None;decision='defer';permission=False
    for option in ranked:
        if option['wait_s']>1e-10:
            selected=option;decision='wait_at_protected_home';break
        answer=guard_one_candidate(option['nominal_plan'],now,physical_state,physical_config,
            directional_request=directional_request,allow_synthetic=allow_synthetic)
        checked.append({'candidate_key':candidate_key(option),**answer})
        if answer['guard']['allowed']:
            selected=option;decision='start_permitted_for_next_supervision_window';permission=True;break
    elapsed=perf_counter()-begin;overrun=elapsed>physical_config.planning_budget_s
    if permission and physical_config.enforce_compute_budget and overrun:
        permission=False;decision='compute_deadline_watchdog_defer'
    if fingerprint!=json.dumps(_plain(asdict(physical_config)),sort_keys=True):
        raise AssertionError('Health routing changed the physical config')
    return {'decision':decision,'permission':permission,'selected_candidate':None if selected is None else candidate_record(selected),
        'nominal_plan':None if selected is None else selected['nominal_plan'],
        'ranked_candidates':[candidate_record(o) for o in ranked],'guard_checks':checked,'health_prediction':health,
        'forecast_actuator_models':list(forecast_config.actuator_models),
        'physical_actuator_models':list(physical_config.actuator_models),'physical_config_unchanged':True,
        'health_scope':'utility_only_not_a_physical_delay_or_deceleration_bound',
        'monitor_utility_enabled':physical_config.enable_monitor_utility,
        'compute_seconds':elapsed,'compute_overrun':overrun,
        'timing_mode':'measured_watchdog' if physical_config.enforce_compute_budget else 'conditional_reserved_budget_fixture',
        'scope':'one_decision_integration_only_no_actuation_no_full_rollout_or_hardware_claim'}


def candidate_key(option):
    return [float(option['release_at']),float(option['speed']),float(option['return_speed'])]


def candidate_record(option):
    return {k:_plain(v) for k,v in option.items() if k!='nominal_plan'}


class _LastCompletedMeasurementPredictor:
    def predict(self,x):return np.asarray(x,float)[:,[7,10]]


def fixture_health(now,delay,acceleration):
    command=now-1.;onset=command+delay;stop=onset+1./acceleration
    record=BrakeMeasurement('fixture-actuator','fixture-session','completed-stop',command,onset,stop,stop+.01,
        1.,25.,1.,0.,1.,'synthetic-completed-stop','synthetic_fixture')
    context=HealthContext('fixture-actuator',now,1.,25.,1.,1.,command)
    model=HealthUtilitySurrogate(_LastCompletedMeasurementPredictor(),model_id='last-measured-stop-utility',
        evidence_kind='synthetic_fixture')
    return model,[record],context


def fixture_directional(state,config,*,role=GeometryRole.OBSTACLE_CENTER):
    tf=TaskFrameTransform('camera','workcell',1,np.eye(4),0.,0.,state.now,config.horizon,
        'independent-identity-fixture','synthetic_fixture','fixture-map')
    support=DirectionalSupportAttestation('fixture-correction','camera',np.diag([.01,.25,.01]),
        'independent-bounded-center-generator','synthetic_fixture',state.now,config.horizon)
    binding=StateTargetBinding(state_support_fingerprint(state),'obstacle-1','workcell','fixture-correction',
        'fixture-map',1,state.now,config.horizon,'independent-object-correspondence-fixture','synthetic_fixture')
    return DirectionalCenterRequest(state.latest.position,np.zeros(3),np.eye(3),np.array([0.,0.,1.]),0.,
        {'kind':'joint_directional_residual_3d','model_id':'fixture-correction','evidence_kind':'synthetic_fixture','q':.01},
        tf,'fixture-correction','camera','fixture-map',1,state.now,state.now,
        config.obstacle_speed_bound,support,binding,role)


def run_fixture(out):
    from workcell_r_v08.environment import generate_episode
    from workcell_r_v08.physics import nominal_robot
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    cfg=ControllerConfig(planning_budget_s=.02,enforce_compute_budget=False,
        actuator_models=((.04,8.),(.10,8.),(.04,4.),(.10,4.)),enable_monitor_utility=True,
        enable_departure_windows=True,phase_speed_profiles=((.8,1.),(.6,1.)),max_capture_age_s=.2)
    rows=[];reordered=0;selected_changed=0;approvals=0
    for domain_index,domain in enumerate(('nominal','joint_shift','out_of_bounds')):
        for i in range(8):
            seed=int(np.random.SeedSequence([20261127,1104,domain_index,i]).generate_state(1)[0])
            e=generate_episode(seed,domain,with_labels=False);now=.12
            state=build_state(e.observations_for_action(0),now,speed_bound=cfg.obstacle_speed_bound,
                acceleration_bound=cfg.obstacle_acceleration_bound,slab_bound=cfg.obstacle_z_bound)
            results={}
            for name,delay,accel in (('healthy_hint',.025,8.),('worn_hint',.15,3.)):
                model,history,context=fixture_health(now,delay,accel)
                result=plan_one_decision(state,now,e.dwell,cfg,health_model=model,health_records=history,health_context=context)
                result.pop('nominal_plan');results[name]=result;approvals+=int(result['permission'])
            a,b=results['healthy_hint'],results['worn_hint']
            keys=lambda r:[candidate_key(o) for o in r['ranked_candidates']]
            changed=keys(a)!=keys(b);reordered+=int(changed)
            selected_changed+=int(a['selected_candidate'] is not None and b['selected_candidate'] is not None
                and candidate_key(a['selected_candidate'])!=candidate_key(b['selected_candidate']))
            rows.append({'parent':seed,'domain_for_scoring_only':domain,'rank_changed':changed,'results':results})
    center_cfg=replace(cfg,obstacle_speed_bound=.1,obstacle_acceleration_bound=0.,
        enable_departure_windows=False,phase_speed_profiles=())
    now=.85;obs=Observation('center-fixture',now,now,np.array([.55,0.,0.]),.26)
    state=build_state([obs],now,speed_bound=.1,acceleration_bound=0.,slab_bound=.08)
    request=fixture_directional(state,center_cfg)
    plan=nominal_robot(0.,.3,5.,vmax=.8)
    base=guard_one_candidate(plan,now,state,center_cfg)
    attested=guard_one_candidate(plan,now,state,center_cfg,directional_request=request,allow_synthetic=True)
    no_evidence=guard_one_candidate(plan,now,state,center_cfg,directional_request=replace(request,physical_attestation=None),allow_synthetic=True)
    body_mismatch=guard_one_candidate(plan,now,state,center_cfg,
        directional_request=replace(request,role=GeometryRole.OCCUPIED_BODY,extent_half_sizes=np.ones(3)*.1),allow_synthetic=True)
    result={'status':'SEPARATE_SYNTHETIC_ONE_DECISION_INTEGRATION','main_study_used_this_bridge':False,
        'health_fixture':{'parents':len(rows),'decisions':2*len(rows),'rankings_changed':reordered,
            'chosen_candidate_changed':selected_changed,'start_permissions':approvals,
            'catalog_models_per_approval':len(cfg.actuator_models),'actual_trained_PHT_used':False},
        'directional_center_fixture':{'base':base,'attested':attested,'no_evidence':no_evidence,'body_mismatch':body_mismatch},
        'scope':'causal external-model wiring and exact guard smoke; no full rollout, actual detector, hardware improvement or safety certification',
        'model_used':'last-completed-measurement synthetic utility baseline, not original PHT LSTM'}
    (out/'summary.json').write_text(json.dumps(_plain(result),indent=2,allow_nan=False)+'\n')
    (out/'decisions.json').write_text(json.dumps(_plain(rows),indent=2,allow_nan=False)+'\n')
    return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);args=p.parse_args()
    result=run_fixture(args.out)
    print(json.dumps(_plain({'status':result['status'],'health':result['health_fixture'],
        'base_guard':result['directional_center_fixture']['base']['guard']['allowed'],
        'attested_guard':result['directional_center_fixture']['attested']['guard']['allowed']}),indent=2))
