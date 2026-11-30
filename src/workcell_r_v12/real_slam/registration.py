"""Robust rigid workcell registration from independent physical landmarks.

Fit residuals are empirical diagnostics. They are not converted into a physical
error support. A separately calibrated support is required by bind_registered.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from itertools import combinations
import hashlib
import json
import math
import numpy as np
from workcell_r_v10.real_slam.contracts import FrameBinding, TaskFrameGate, _rigid


KINDS=('external_fiducial','calibrated_workcell_anchor','independent_registration')


@dataclass(frozen=True)
class AnchorObservation:
    observation_id: str
    landmark_id: str
    session_id: str
    map_id: int
    map_revision: int
    task_frame: str
    captured_at: float
    available_at: float
    map_point: tuple[float,float,float]
    task_point: tuple[float,float,float]
    evidence_kind: str
    calibration_id: str

    def __post_init__(self):
        if not all((self.observation_id,self.landmark_id,self.session_id,self.task_frame,self.calibration_id)):
            raise ValueError('Missing physical anchor provenance')
        if self.evidence_kind not in KINDS:
            raise ValueError('External measured registration required; evaluation GT is excluded')
        vals=(self.captured_at,self.available_at,*self.map_point,*self.task_point)
        if not all(math.isfinite(x) for x in vals) or self.available_at<self.captured_at:
            raise ValueError('Invalid anchor timing or coordinates')
        if len(self.map_point)!=3 or len(self.task_point)!=3:
            raise ValueError('Three-dimensional landmarks required')


@dataclass(frozen=True)
class RegistrationSupport:
    evidence_id: str
    calibration_id: str
    task_frame: str
    translation_bound_m: float
    rotation_bound_rad: float
    valid_from: float
    valid_until: float
    source_kind: str='independent_physical_calibration'

    def __post_init__(self):
        if not all((self.evidence_id,self.calibration_id,self.task_frame)):
            raise ValueError('Missing calibration evidence')
        if self.source_kind!='independent_physical_calibration':
            raise ValueError('Empirical fit residual or evaluation GT cannot define physical support')
        vals=(self.translation_bound_m,self.rotation_bound_rad,self.valid_from,self.valid_until)
        if not all(math.isfinite(x) for x in vals) or self.translation_bound_m<0 or not 0<=self.rotation_bound_rad<=math.pi:
            raise ValueError('Invalid independently calibrated support')
        if self.valid_until<=self.valid_from:raise ValueError('Invalid calibration validity')

    def point_error_bound(self, map_point_radius_m):
        if not math.isfinite(map_point_radius_m) or map_point_radius_m<0:
            raise ValueError('Finite point radius required')
        return self.translation_bound_m+2*map_point_radius_m*math.sin(self.rotation_bound_rad/2)


@dataclass(frozen=True)
class RegistrationResult:
    task_from_map: tuple[float,...]
    map_id: int
    map_revision: int
    task_frame: str
    session_id: str
    calibration_id: str
    evidence_kind: str
    fitted_at: float
    inlier_ids: tuple[str,...]
    rejected_ids: tuple[str,...]
    validation_ids: tuple[str,...]
    fit_rmse_m: float
    heldout_max_error_m: float
    evidence_digest: str


class RegisteredTaskFrameGate(TaskFrameGate):
    """Keep registration uncertainty attached to every later task-frame output."""
    def __init__(self,*args,**kwargs):
        self.registration_support=None
        super().__init__(*args,**kwargs)

    def _revoke(self,*args,**kwargs):
        self.registration_support=None
        return super()._revoke(*args,**kwargs)

    def decision(self,now):
        answer=super().decision(now)
        if not answer['ready']:return answer
        support=self.registration_support
        if support is None or not support.valid_from<=now<support.valid_until:
            self._revoke('registration_uncertainty_unbound_or_expired',now)
            return super().decision(now)
        pose=_rigid(self.latest.pose)
        answer.update(registration_translation_bound_m=support.translation_bound_m,
            registration_rotation_bound_rad=support.rotation_bound_rad,
            registration_only_point_error_bound_m=support.point_error_bound(float(np.linalg.norm(pose[:3,3]))),
            total_task_pose_error_bound_m=None,physical_control_support_complete=False,
            uncertainty_scope='external transform support only; SLAM pose error support remains separate')
        return answer


def rigid_fit(source,target):
    """Kabsch least squares, metric SE(3), no scale fitting."""
    x=np.asarray(source,float);y=np.asarray(target,float)
    if x.shape!=y.shape or x.ndim!=2 or x.shape[1]!=3 or len(x)<3:
        raise ValueError('At least three matched 3D landmarks required')
    xc=x-x.mean(axis=0);yc=y-y.mean(axis=0)
    for a in (xc,yc):
        singular=np.linalg.svd(a,compute_uv=False)
        if singular[1]<1e-5:raise ValueError('Collinear or coincident anchors')
    u,_,vt=np.linalg.svd(xc.T@yc)
    d=np.eye(3);d[2,2]=np.linalg.det(vt.T@u.T)
    r=vt.T@d@u.T;t=y.mean(axis=0)-r@x.mean(axis=0)
    transform=np.eye(4);transform[:3,:3]=r;transform[:3,3]=t
    return _rigid(transform)


def register_anchors(fit_observations,validation_observations,*,now,
                     inlier_threshold_m=.015,validation_threshold_m=.02,
                     min_inliers=4,max_hypotheses=256,max_age_s=.5):
    fit=tuple(fit_observations);validation=tuple(validation_observations);all_obs=fit+validation
    if len(fit)<min_inliers or len(validation)<3 or min_inliers<3:
        raise ValueError('Separate fit and validation anchor sets required')
    if not math.isfinite(now) or min(inlier_threshold_m,validation_threshold_m,max_age_s)<=0:
        raise ValueError('Invalid registration limits')
    if len({x.observation_id for x in all_obs})!=len(all_obs):
        raise ValueError('Fit/validation observations must be disjoint')
    if len(fit)>64 or not isinstance(max_hypotheses,int) or max_hypotheses<1:
        raise ValueError('Bounded registration requires at most 64 fit anchors and a positive hypothesis budget')
    if len({x.landmark_id for x in all_obs})!=len(all_obs):
        raise ValueError('Repeated physical landmarks cannot inflate the independent validation evidence')
    # Distinct held-out physical landmarks avoid repeating the fitted coordinates.
    if {x.landmark_id for x in fit}&{x.landmark_id for x in validation}:
        raise ValueError('Held-out validation landmarks overlap fitted landmarks')
    context={(x.map_id,x.map_revision,x.task_frame,x.session_id,x.calibration_id,x.evidence_kind) for x in all_obs}
    if len(context)!=1:raise ValueError('Registration context changed')
    if any(x.available_at>now or now-x.captured_at>max_age_s for x in all_obs):
        raise ValueError('Future or stale registration observation')
    x=np.array([o.map_point for o in fit]);y=np.array([o.task_point for o in fit])
    best=None
    # Deterministic bounded subset sampling, independent of validation residuals.
    triples=list(combinations(range(len(fit)),3))
    if len(triples)>max_hypotheses:
        take=np.linspace(0,len(triples)-1,max_hypotheses,dtype=int);triples=[triples[i] for i in take]
    for triple in triples:
        try:t=rigid_fit(x[list(triple)],y[list(triple)])
        except ValueError:continue
        residual=np.linalg.norm(x@t[:3,:3].T+t[:3,3]-y,axis=1)
        inliers=residual<=inlier_threshold_m
        rank=(int(inliers.sum()),-float(np.square(residual[inliers]).sum()))
        if best is None or rank>best[0]:best=(rank,inliers)
    if best is None or best[0][0]<min_inliers:raise ValueError('Insufficient consistent fit anchors')
    inliers=best[1];t=rigid_fit(x[inliers],y[inliers])
    final_residual=np.linalg.norm(x@t[:3,:3].T+t[:3,3]-y,axis=1)
    if np.any(final_residual[inliers]>inlier_threshold_m):raise ValueError('Refined fit exceeds registered inlier limit')
    vx=np.array([o.map_point for o in validation]);vy=np.array([o.task_point for o in validation])
    # Geometry check only. The transform is not re-fitted on validation.
    rigid_fit(vx,vy)
    heldout=np.linalg.norm(vx@t[:3,:3].T+t[:3,3]-vy,axis=1)
    if heldout.max()>validation_threshold_m:raise ValueError('Held-out physical anchor validation failed')
    context_tuple=next(iter(context))
    digest=hashlib.sha256(json.dumps([asdict(o) for o in all_obs],sort_keys=True).encode()).hexdigest()
    return RegistrationResult(tuple(t.ravel()),*context_tuple,float(now),
        tuple(o.observation_id for o,ok in zip(fit,inliers) if ok),
        tuple(o.observation_id for o,ok in zip(fit,inliers) if not ok),
        tuple(o.observation_id for o in validation),float(np.sqrt(np.mean(final_residual[inliers]**2))),
        float(heldout.max()),digest)


def bind_registered(gate:RegisteredTaskFrameGate,result:RegistrationResult,support:RegistrationSupport|None,*,now,expires_at):
    if not isinstance(gate,RegisteredTaskFrameGate):
        raise ValueError('Use RegisteredTaskFrameGate to propagate uncertainty on every later decision')
    if support is None:raise ValueError('Independent physical registration uncertainty support missing')
    if not support.valid_from<=now<expires_at<=support.valid_until:
        raise ValueError('Requested registration horizon exceeds physical calibration validity')
    if (support.task_frame,support.calibration_id)!=(result.task_frame,result.calibration_id):
        raise ValueError('Physical calibration does not match registration')
    pub=gate.latest
    if pub is None or (pub.map_id,pub.revision)!=(result.map_id,result.map_revision):
        raise ValueError('Fit belongs to another map identity/revision')
    if result.fitted_at<pub.available_at or result.fitted_at>now:
        raise ValueError('Registration predates current publication or is in the future')
    binding=FrameBinding(result.task_frame,gate.epoch,pub.map_id,pub.revision,pub.source_id,
        result.fitted_at,float(expires_at),result.task_from_map,
        'registration:'+result.evidence_digest+':'+support.evidence_id,result.evidence_kind)
    gate.registration_support=support
    try:decision=gate.bind(binding,now)
    except Exception:
        gate.registration_support=None
        raise
    decision['registration_translation_bound_m']=support.translation_bound_m
    decision['registration_rotation_bound_rad']=support.rotation_bound_rad
    decision['support_scope']='caller-supplied independent physical calibration; residuals remain empirical'
    return decision
