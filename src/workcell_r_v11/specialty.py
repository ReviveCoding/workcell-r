"""Causal health utilities and directional occupancy with evidence separation.

The health regressors here are lightweight baselines and an external-model
adapter. They are not a reproduction or retraining of the user's PHT LSTM.
Directional residual calibration is joint in 3D. It cannot narrow a physical
guard unless a separately supplied physical support contract is valid.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np

from workcell_r_v08.runtime import Observation
from workcell_r_v10.contracts import (TaskFrameTransform, ActuatorSupportAttestation,
    catalog_fingerprint, resolve_actuator_catalog, calibrate_actuator_catalog)


EVIDENCE_KINDS = ('measured_external', 'synthetic_fixture')
FEATURE_NAMES = ('load_kg', 'temperature_c', 'initial_speed_m_s', 'health_counter',
    'session_elapsed_s', 'arrived_history_count', 'last_measurement_age_s',
    'last_delay_s', 'ewma_delay_s', 'delay_slope_per_s', 'last_deceleration',
    'ewma_deceleration', 'deceleration_slope_per_s', 'cumulative_observed_stress')


@dataclass(frozen=True)
class BrakeMeasurement:
    """Completed braking measurement with explicit observation availability.

    Acceleration is the average speed reduction over the measured braking
    interval. It is a regression target, not a lower bound over a full stop.
    A real acceleration-support attestation still needs its own instrumentation
    and physical validation. Command, onset, and stop timestamps share a clock.
    """
    session_id: str
    parent_id: str
    sample_id: str
    command_at: float
    brake_onset_at: float
    stopped_at: float
    available_at: float
    load_kg: float
    temperature_c: float
    initial_speed_m_s: float
    final_speed_m_s: float
    health_counter: float
    evidence_id: str
    evidence_kind: str

    def __post_init__(self):
        names = ('command_at','brake_onset_at','stopped_at','available_at','load_kg',
            'temperature_c','initial_speed_m_s','final_speed_m_s','health_counter')
        if (not all(getattr(self, s) for s in ('session_id','parent_id','sample_id','evidence_id'))
                or self.evidence_kind not in EVIDENCE_KINDS
                or not np.isfinite([getattr(self, s) for s in names]).all()
                or not self.command_at <= self.brake_onset_at < self.stopped_at <= self.available_at
                or self.load_kg < 0 or self.health_counter < 0
                or not 0 <= self.final_speed_m_s < self.initial_speed_m_s):
            raise ValueError('Invalid completed braking record or provenance')

    @property
    def delay_s(self):
        return self.brake_onset_at - self.command_at

    @property
    def mean_deceleration_m_s2(self):
        return (self.initial_speed_m_s - self.final_speed_m_s) / (self.stopped_at - self.brake_onset_at)


@dataclass(frozen=True)
class HealthContext:
    session_id: str
    now: float
    load_kg: float
    temperature_c: float
    initial_speed_m_s: float
    health_counter: float
    session_started_at: float

    def __post_init__(self):
        values = (self.now,self.load_kg,self.temperature_c,self.initial_speed_m_s,
                  self.health_counter,self.session_started_at)
        if (not self.session_id or not np.isfinite(values).all()
                or self.load_kg < 0 or self.initial_speed_m_s <= 0
                or self.health_counter < 0 or self.session_started_at > self.now):
            raise ValueError('Invalid current health context')


def causal_health_features(records, context, *, window=6, defaults=(.10, 4.)):
    """Build utility features only from fully arrived past stops in this session."""
    if not isinstance(context, HealthContext) or window < 1:
        raise ValueError('Current context and positive history window required')
    records = tuple(records)
    if any(not isinstance(r, BrakeMeasurement) for r in records):
        raise TypeError('BrakeMeasurement records required')
    ids = [(r.session_id,r.sample_id) for r in records]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate physical stop identity')
    past = sorted((r for r in records if r.session_id == context.session_id
                   and r.available_at <= context.now and r.command_at < context.now),
                  key=lambda r:(r.command_at,r.available_at,r.sample_id))
    recent = past[-window:]
    if recent:
        delay = np.array([r.delay_s for r in recent])
        decel = np.array([r.mean_deceleration_m_s2 for r in recent])
        weight = .5 ** np.arange(len(recent)-1,-1,-1)
        weight /= weight.sum()
        last = recent[-1]
        gap = max(1e-9, last.command_at - recent[0].command_at)
        ds = (delay[-1]-delay[0])/gap if len(recent)>1 else 0.
        aa = (decel[-1]-decel[0])/gap if len(recent)>1 else 0.
        summary = (context.now-last.available_at,delay[-1],float(weight@delay),ds,
                   decel[-1],float(weight@decel),aa)
    else:
        summary = (context.now-context.session_started_at,defaults[0],defaults[0],0.,
                   defaults[1],defaults[1],0.)
    # This is an explicit engineered time/usage feature, not a learned PHT
    # network health state and not an RUL-to-braking transfer claim.
    stress = sum(r.load_kg * r.initial_speed_m_s**2 * max(1.,r.temperature_c/25.) for r in past)
    x = np.array([context.load_kg,context.temperature_c,context.initial_speed_m_s,
        context.health_counter,context.now-context.session_started_at,len(past),
        *summary,stress],dtype=float)
    return x, {'used_sample_ids':[r.sample_id for r in recent],
        'used_history_count':len(past),'latest_available_at':max((r.available_at for r in past),default=None),
        'scope':'causal_utility_features_no_physical_support_change'}


def validate_session_splits(splits):
    """A session and an independent parent must belong to one stage only."""
    owner_s, owner_p, owner_i = {}, {}, {}
    for stage, records in splits.items():
        for r in records:
            if not isinstance(r, BrakeMeasurement):
                raise TypeError('BrakeMeasurement records required')
            for value, owners, label in ((r.session_id,owner_s,'session'),
                    (r.parent_id,owner_p,'parent'),((r.session_id,r.sample_id),owner_i,'sample')):
                if value in owners and owners[value] != stage:
                    raise ValueError('Cross-stage '+label+' leakage')
                if label == 'sample' and value in owners:
                    raise ValueError('Duplicate sample identity')
                owners[value] = stage
    return {'sessions':len(owner_s),'parents':len(owner_p),'samples':len(owner_i),
            'split_disjoint':True}


def training_arrays(records):
    records = tuple(records)
    by_session = {}
    for r in records:
        by_session.setdefault(r.session_id, []).append(r)
    rows, targets, ids, provenance = [], [], [], []
    for session in sorted(by_session):
        ordered = sorted(by_session[session],key=lambda r:r.command_at)
        start = ordered[0].command_at
        for r in ordered:
            context = HealthContext(r.session_id,r.command_at,r.load_kg,r.temperature_c,
                r.initial_speed_m_s,r.health_counter,start)
            x, receipt = causal_health_features(ordered,context)
            rows.append(x);targets.append([r.delay_s,r.mean_deceleration_m_s2])
            ids.append(r.sample_id);provenance.append(receipt)
    if not rows:
        raise ValueError('No completed records')
    return np.array(rows),np.array(targets),ids,provenance


class HealthUtilitySurrogate:
    """Small regression baseline or external PHT-model adapter, utility only."""
    def __init__(self, predictor, *, feature_indices=None, model_id,
                 training_session_ids=(), evidence_kind='measured_external'):
        if not model_id or evidence_kind not in EVIDENCE_KINDS or not hasattr(predictor,'predict'):
            raise ValueError('Fixed predictor and explicit provenance required')
        self.predictor = predictor
        self.feature_indices = tuple(range(len(FEATURE_NAMES))) if feature_indices is None else tuple(feature_indices)
        self.model_id = str(model_id)
        self.training_session_ids = tuple(map(str,training_session_ids))
        self.evidence_kind = evidence_kind

    def predict(self, records, context):
        x, used = causal_health_features(records,context)
        values = np.asarray(self.predictor.predict(x[None,list(self.feature_indices)]),float).reshape(-1)
        if values.shape != (2,) or not np.isfinite(values).all():
            raise ValueError('Predictor must return delay and mean deceleration')
        return {'predicted_delay_s':max(0.,float(values[0])),
            'predicted_mean_deceleration_m_s2':max(1e-6,float(values[1])),
            'model_id':self.model_id,'evidence_kind':self.evidence_kind,
            'scope':'utility_only_no_guard_support_narrowing','causal_features':used}


def calibrate_joint_directional_residuals(centers, truth, shape, parent_ids, *,
        model_id, evidence_id, evidence_kind, coverage=.95,
        training_parent_ids=(), shape_training_parent_ids=()):
    """One multivariate score per independent calibration parent.

    shape maps a unit Euclidean ball to an ellipsoid and must already be frozen
    from training. A single norm score calibrates the whole 3D residual; three
    independent per-axis intervals are never multiplied into a joint claim.
    """
    x,y = np.asarray(centers,float),np.asarray(truth,float)
    L = np.asarray(shape,float)
    ids = tuple(map(str,parent_ids))
    if (x.ndim != 2 or x.shape[1] != 3 or x.shape != y.shape or not len(x)
            or not np.isfinite(x).all() or not np.isfinite(y).all()
            or L.shape != (3,3) or not np.isfinite(L).all()
            or np.linalg.svd(L,compute_uv=False).min() <= 1e-9
            or len(ids) != len(x) or len(set(ids)) != len(ids)
            or not model_id or not evidence_id or evidence_kind not in EVIDENCE_KINDS
            or not 0 < coverage < 1):
        raise ValueError('Frozen nonsingular shape and unique independent 3D calibration parents required')
    if set(ids) & (set(map(str,training_parent_ids)) | set(map(str,shape_training_parent_ids))):
        raise ValueError('Residual calibration overlaps model or shape fitting')
    score = np.linalg.norm(np.linalg.solve(L,(y-x).T).T,axis=1)
    rank = int(np.ceil((len(score)+1)*coverage))
    q = float(np.sort(score)[rank-1]) if rank<=len(score) else None
    return {'kind':'joint_directional_residual_3d','model_id':str(model_id),
        'evidence_id':str(evidence_id),'evidence_kind':evidence_kind,'shape':L.tolist(),
        'q':q,'rank':rank,'n':len(score),'vacuous':q is None,'coverage_target':float(coverage),
        'parent_ids':list(ids),'shape_sha256':hashlib.sha256(L.astype('<f8').tobytes()).hexdigest(),
        'scope':'joint3D marginal residual coverage under exchangeability; statistical only'}


@dataclass(frozen=True)
class DirectionalSupportAttestation:
    model_id: str
    source_frame: str
    residual_shape: np.ndarray
    evidence_id: str
    evidence_kind: str
    issued_at: float
    valid_until: float

    def __post_init__(self):
        L = np.array(self.residual_shape,float,copy=True)
        if (not self.model_id or not self.source_frame or not self.evidence_id
                or self.evidence_kind not in EVIDENCE_KINDS or L.shape!=(3,3)
                or not np.isfinite(L).all() or not np.isfinite([self.issued_at,self.valid_until]).all()
                or self.issued_at>self.valid_until):
            raise ValueError('Invalid independent directional physical support contract')
        L.setflags(write=False)
        object.__setattr__(self,'residual_shape',L)


@dataclass(frozen=True)
class DirectionalOccupancy:
    """Minkowski sum: box + residual ellipsoid + depth segment + error ball."""
    center: np.ndarray
    extent_half_sizes: np.ndarray
    extent_axes: np.ndarray
    residual_shape: np.ndarray
    depth_axis: np.ndarray
    depth_error_bound: float
    isotropic_error_bound: float
    speed_bound: float
    captured_at: float
    available_at: float
    valid_until: float
    task_frame: str
    evidence_id: str

    def __post_init__(self):
        for name,shape in (('center',(3,)),('extent_half_sizes',(3,)),('extent_axes',(3,3)),
                           ('residual_shape',(3,3)),('depth_axis',(3,))):
            a=np.array(getattr(self,name),float,copy=True)
            if a.shape!=shape or not np.isfinite(a).all():
                raise ValueError('Invalid directional '+name)
            a.setflags(write=False);object.__setattr__(self,name,a)
        if (np.any(self.extent_half_sizes<0)
                or not np.allclose(self.extent_axes.T@self.extent_axes,np.eye(3),atol=1e-9,rtol=0)
                or not np.isclose(np.linalg.norm(self.depth_axis),1.,atol=1e-9,rtol=0)
                or any(not np.isfinite(v) or v<0 for v in
                    (self.depth_error_bound,self.isotropic_error_bound,self.speed_bound))
                or not self.captured_at<=self.available_at<=self.valid_until
                or not np.isfinite([self.captured_at,self.available_at,self.valid_until]).all()
                or not self.task_frame or not self.evidence_id):
            raise ValueError('Invalid directional occupancy geometry or time contract')

    @property
    def static_outer_radius(self):
        return (float(np.linalg.norm(self.extent_half_sizes))
            +float(np.linalg.norm(self.residual_shape,ord=2))
            +self.depth_error_bound+self.isotropic_error_bound)

    def support(self,directions,times):
        n=np.atleast_2d(np.asarray(directions,float))
        t=np.broadcast_to(np.asarray(times,float),(len(n),))
        if (n.shape[1]!=3 or not np.isfinite(n).all() or not np.isfinite(t).all()
                or np.any(t<self.available_at) or np.any(t>self.valid_until)):
            raise ValueError('Only available, temporally valid occupancy can be queried')
        norm=np.linalg.norm(n,axis=1)
        return (np.abs(n@self.extent_axes)@self.extent_half_sizes
            +np.linalg.norm(n@self.residual_shape,axis=1)
            +np.abs(n@self.depth_axis)*self.depth_error_bound
            +norm*(self.isotropic_error_bound+self.speed_bound*(t-self.captured_at)))

    def distance_lower(self,points,times):
        p=np.atleast_2d(np.asarray(points,float));t=np.broadcast_to(np.asarray(times,float),(len(p),))
        delta=p-self.center
        norm=np.linalg.norm(delta,axis=1)
        directions=np.divide(delta,np.maximum(norm[:,None],1e-300))
        plane=norm-self.support(directions,t)
        # Every direction is a valid supporting-halfspace certificate. Axis
        # probes add work-independent alternatives, never a primal distance.
        for axis in np.vstack((np.eye(3),-np.eye(3))):
            ns=np.broadcast_to(axis,(len(p),3))
            plane=np.maximum(plane,delta@axis-self.support(ns,t))
        allowance=256*np.finfo(float).eps*(1+norm+self.static_outer_radius+self.speed_bound*np.abs(t-self.captured_at))
        return np.maximum(0.,plane-allowance)

    def conservative_observation(self,capture_id):
        return Observation(str(capture_id),self.captured_at,self.available_at,
            self.center,self.static_outer_radius,valid=True)


def resolve_directional_occupancy(center,extent_half_sizes,extent_axes,depth_axis,
        depth_error_bound,calibration,transform,*,model_id,source_frame,map_id,map_revision,
        captured_at,available_at,now,required_until,speed_bound,
        physical_attestation=None,base_observation=None,max_age=.2,allow_synthetic=False):
    """Resolve independent physical shape; statistics alone retain base support.

    The physical error ellipsoid comes from the external attestation, not the
    learned quantile. The learned shape is reported only for utility/diagnostic
    comparison. A supplied baseline Observation remains untouched on fallback.
    """
    result={'accepted':False,'occupancy':None,'observation':base_observation,
        'fallback':True,'reason':'no_physical_directional_support',
        'physical_support_proved_by_code':False,'statistical_q':calibration.get('q'),
        'scope':'external directional support adapter; no detector or hardware experiment'}
    values=(captured_at,available_at,now,required_until,speed_bound,max_age,depth_error_bound)
    if (not np.isfinite(values).all() or speed_bound<0 or max_age<0 or depth_error_bound<0
            or not captured_at<=available_at<=now<=required_until or now-captured_at>max_age):
        result['reason']='invalid_or_stale_time';return result
    if (not isinstance(transform,TaskFrameTransform) or transform.available_at>now
            or transform.valid_until<required_until or source_frame!=transform.source_frame
            or str(map_id)!=str(transform.native_map_id) or map_revision!=transform.map_revision
            or calibration.get('kind')!='joint_directional_residual_3d'
            or calibration.get('model_id')!=model_id):
        result['reason']='frame_model_or_horizon_mismatch';return result
    a=physical_attestation
    if (not isinstance(a,DirectionalSupportAttestation) or a.model_id!=model_id
            or a.source_frame!=source_frame or a.issued_at>now or a.valid_until<required_until):
        return result
    if not allow_synthetic and any(k!='measured_external' for k in
            (a.evidence_kind,transform.evidence_kind,calibration.get('evidence_kind'))):
        result['reason']='synthetic_fixture_not_deployment_evidence';return result
    p=np.asarray(center,float);extent=np.asarray(extent_half_sizes,float);axes=np.asarray(extent_axes,float)
    depth=np.asarray(depth_axis,float)
    if (p.shape!=(3,) or extent.shape!=(3,) or axes.shape!=(3,3) or depth.shape!=(3,)
            or not np.isfinite(np.r_[p,extent,axes.ravel(),depth]).all() or np.any(extent<0)):
        raise ValueError('Finite center, object extent, orientation, and depth axis required')
    R=transform.transform[:3,:3]
    task=R@p+transform.transform[:3,3]
    # Rotation uncertainty affects the whole source occupancy, not only its
    # center. This includes object extent and residual/depth displacement.
    source_radius=float(np.linalg.norm(extent)+np.linalg.norm(a.residual_shape,ord=2)+depth_error_bound)
    transform_radius=(transform.translation_error_bound
        +2*(np.linalg.norm(p)+source_radius)*math.sin(transform.rotation_error_bound_rad/2))
    occupancy=DirectionalOccupancy(task,extent,R@axes,R@a.residual_shape,R@depth,
        float(depth_error_bound),float(transform_radius),float(speed_bound),float(captured_at),
        float(max(available_at,transform.available_at)),float(min(a.valid_until,transform.valid_until)),
        transform.task_frame,a.evidence_id)
    result.update(accepted=True,occupancy=occupancy,observation=None,fallback=False,
        reason='independently_attested_directional_support',
        physical_evidence_id=a.evidence_id,task_frame=transform.task_frame,
        native_map_id=str(map_id),map_revision=int(map_revision),
        transform_error_radius=float(transform_radius))
    return result


def run_synthetic_fixture(out):
    """Independent-session development fixture; no real PHT/ABC result claim."""
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(202611271102)
    splits={name:[] for name in ('train','calibration','test')}
    for session in range(26):
        stage='train' if session<16 else 'calibration' if session<20 else 'test'
        sid=f'synthetic-session-{session:02d}'
        initial=rng.uniform(.0,.15);slope=rng.uniform(.007,.014)
        for k in range(40):
            now=2.*k;load=float(rng.uniform(.5,3));temp=float(22+.5*k+rng.normal(0,1))
            speed=float(rng.uniform(.5,1.5));health=initial+slope*k
            delay=max(.01,.025+.055*health+.006*load+.0003*(temp-25)+rng.normal(0,.002))
            decel=max(1.,9.-4.*health-.55*load-.025*(temp-25)+rng.normal(0,.12))
            onset=now+delay;stop=onset+speed/decel
            splits[stage].append(BrakeMeasurement(sid,sid,f'{sid}-{k}',now,onset,stop,stop+.01,
                load,temp,speed,0.,float(k),'synthetic-braking-generator-v1','synthetic_fixture'))
    split_receipt=validate_session_splits(splits)
    arrays={name:training_arrays(records) for name,records in splits.items()}
    X,Y,_,_=arrays['train']; Xt,Yt,ids,provenance=arrays['test']
    # Context and history baselines have identical train sessions and targets.
    models={}
    predictions={'last_measurement':Xt[:,[7,10]],'ewma_history':Xt[:,[8,11]]}
    for name,indices in (('context_ridge',(0,1,2)),('health_history_ridge',tuple(range(len(FEATURE_NAMES))))):
        model=make_pipeline(StandardScaler(),Ridge(alpha=1.))
        model.fit(X[:,indices],Y)
        predictions[name]=model.predict(Xt[:,indices]);models[name]=model
    metrics={}
    for name,pred in predictions.items():
        metrics[name]={'delay_mae_s':float(np.mean(np.abs(pred[:,0]-Yt[:,0]))),
            'mean_deceleration_mae_m_s2':float(np.mean(np.abs(pred[:,1]-Yt[:,1]))),
            'test_stops':len(Yt),'independent_test_sessions':6}
    Xc,Yc,_,_=arrays['calibration']
    cal_prediction=models['health_history_ridge'].predict(Xc)
    normalized_error=np.max(np.abs(cal_prediction-Yc)/np.array([.01,1.]),axis=1)
    # The calibration unit is the session, not its 40 correlated stops. Four
    # sessions cannot yield a nonvacuous 95% split-conformal maximum score.
    session_scores=[float(normalized_error[i:i+40].max()) for i in range(0,len(Yc),40)]
    health_rank=int(np.ceil((len(session_scores)+1)*.95))
    health_q=sorted(session_scores)[health_rank-1] if health_rank<=len(session_scores) else None
    shape=np.diag([.045,.012,.008])
    residual=rng.normal(size=(400,3))@shape.T
    cal=calibrate_joint_directional_residuals(np.zeros((200,3)),residual[:200],shape,
        [f'cal-scene-{i}' for i in range(200)],model_id='fixture-abc-adapter',
        evidence_id='synthetic-anisotropic-residuals-v1',evidence_kind='synthetic_fixture',coverage=.95,
        shape_training_parent_ids=['synthetic-shape-training'])
    score=np.linalg.norm(np.linalg.solve(shape,residual[200:].T).T,axis=1)
    covered=int(np.sum(score<=cal['q']))
    physical_shape=DirectionalOccupancy(np.zeros(3),np.array([.2,.02,.03]),np.eye(3),
        np.diag([.1,.01,.015]),np.array([0.,0,1]),.025,.01,0.,0.,0.,2.,'synthetic-workcell',
        'independent-generator-support-fixture')
    queries=rng.normal(size=(200,3));queries/=np.linalg.norm(queries,axis=1)[:,None];queries*=.6
    directional=physical_shape.distance_lower(queries,0.)
    spherical=np.maximum(0.,np.linalg.norm(queries,axis=1)-physical_shape.static_outer_radius)
    result={'status':'SYNTHETIC_FIXTURE_ONLY','split_receipt':split_receipt,
        'counts':{k:len(v) for k,v in splits.items()},'feature_names':list(FEATURE_NAMES),
        'health_model_metrics':metrics,
        'health_session_calibration':{'target_coverage':.95,'independent_calibration_sessions':len(session_scores),
            'session_max_scores':session_scores,'rank':health_rank,'q':health_q,'vacuous':health_q is None,
            'scope':'session maximum over normalized delay/deceleration utility errors; no physical support'},
        'health_claim':'engineered causal feature/ridge baselines; original PHT-LSTM not trained or evaluated',
        'braking_claim':'mean measured deceleration target is not a full-stop physical lower bound',
        'abc_joint3d_calibration':cal,'abc_test':{'covered':covered,'n':len(score),'coverage':covered/len(score)},
        'directional_same_physical_support_fixture':{'queries':len(queries),
            'improved_lower_bounds':int(np.sum(directional>spherical+1e-10)),
            'mean_distance_lower_gain_m':float(np.mean(directional-spherical)),
            'maximum_gain_m':float(np.max(directional-spherical)),
            'scope':'bounded synthetic Minkowski body versus its spherical outer representation; separate from Gaussian calibration'},
        'abc_claim':'synthetic residual adapter only; no trained detector or physical support measurement',
        'real_hardware_status':'NOT_AVAILABLE','actual_PHT_LSTM_status':'NOT_RUN',
        'actual_ABC_detector_status':'NOT_RUN'}
    (out/'summary.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    (out/'records.json').write_text(json.dumps({k:[asdict(r) for r in v] for k,v in splits.items()},indent=2)+'\n')
    heldout=[{'sample_id':ids[i],'true_delay_s':float(Yt[i,0]),'true_mean_deceleration':float(Yt[i,1]),
        'causal_used_samples':provenance[i]['used_sample_ids'],
        'predictions':{n:p[i].tolist() for n,p in predictions.items()}} for i in range(len(Yt))]
    (out/'heldout_predictions.json').write_text(json.dumps(heldout,indent=2)+'\n')
    return result


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True)
    args=parser.parse_args()
    result=run_synthetic_fixture(args.out)
    print(json.dumps({'status':result['status'],'metrics':result['health_model_metrics'],
                      'abc_test':result['abc_test']},indent=2))
