"""External ABC/PHT interfaces with explicit evidence and applicability scope.

These helpers are calibration and data contracts, not a trained ABC detector or
PHT LSTM. A statistical prediction set cannot silently replace a deterministic
physical support. Synthetic fixtures are labelled and rejected by live defaults.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import numpy as np
from workcell_r_v08.runtime import Observation


def _identity(values, n):
    ids=tuple(map(str,values))
    if len(ids)!=n or len(set(ids))!=n or not n:
        raise ValueError('Calibration requires unique independent parent identities')
    return ids


def _evidence(kind):
    if kind not in ('measured_external','synthetic_fixture'):
        raise ValueError('Evidence must explicitly identify measured external data or synthetic fixtures')


def _quantile(scores, coverage):
    if not 0<coverage<1:raise ValueError('Coverage must be in (0,1)')
    rank=int(np.ceil((len(scores)+1)*coverage))
    return (float(np.sort(scores)[rank-1]) if rank<=len(scores) else None),rank


def _catalog(models):
    c=tuple((float(d),float(a)) for d,a in models)
    if not c or len(set(c))!=len(c) or any(not np.isfinite(d+a) or d<0 or a<=0 for d,a in c):
        raise ValueError('A unique finite positive-acceleration actuator catalog is required')
    return c


def catalog_fingerprint(models):
    return hashlib.sha256(json.dumps(_catalog(models),separators=(',',':')).encode()).hexdigest()


def _probabilities(values, k):
    p=np.asarray(values,float)
    if p.ndim==1:p=p[None,:]
    if (p.ndim!=2 or p.shape[1]!=k or not len(p) or not np.isfinite(p).all()
            or np.any(p<0) or np.any(p>1) or not np.allclose(p.sum(axis=1),1.,atol=1e-8,rtol=0)):
        raise ValueError('External model probabilities must be finite normalized catalog scores')
    return p


def calibrate_actuator_catalog(probabilities, actual_indices, catalog, parent_ids,
        *, model_id, evidence_id, evidence_kind, coverage=.99, training_parent_ids=()):
    """Split-conformal catalog inclusion diagnostic for an external fixed model."""
    c=_catalog(catalog);p=_probabilities(probabilities,len(c));a=np.asarray(actual_indices)
    if a.shape!=(len(p),) or not np.isin(a,np.arange(len(c))).all():
        raise ValueError('Measured actual finite-catalog labels are required for calibration')
    ids=_identity(parent_ids,len(p));_evidence(evidence_kind)
    if not model_id or not evidence_id or set(ids)&set(map(str,training_parent_ids)):
        raise ValueError('Missing provenance or overlapping fit/calibration parents')
    scores=1-p[np.arange(len(p)),a.astype(int)];q,rank=_quantile(scores,coverage)
    return {'kind':'actuator_catalog_prediction_set','catalog':[list(v) for v in c],
        'catalog_fingerprint':catalog_fingerprint(c),'model_id':str(model_id),
        'evidence_id':str(evidence_id),'evidence_kind':evidence_kind,
        'coverage_target':float(coverage),'n':len(p),'rank':rank,'q':q,
        'parent_ids':list(ids),'vacuous':q is None,
        'scope':'marginal catalog inclusion under exchangeability; not an individual physical bound or a continuous parameter interval'}


@dataclass(frozen=True)
class ActuatorSupportAttestation:
    """An externally supplied physical support contract, not inferred here.

    The caller must possess evidence that actual plant parameters remain within
    allowed_indices for the entire validity interval. This class only validates
    the contract's structure and identity, never proves the underlying physics.
    """
    catalog_fingerprint: str
    allowed_indices: tuple[int,...]
    evidence_id: str
    evidence_kind: str
    issued_at: float
    valid_until: float

    def __post_init__(self):
        _evidence(self.evidence_kind)
        if (not self.catalog_fingerprint or not self.evidence_id or not self.allowed_indices
                or any(not isinstance(i,(int,np.integer)) or i<0 for i in self.allowed_indices)
                or len(set(self.allowed_indices))!=len(self.allowed_indices)
                or not np.isfinite(self.issued_at+self.valid_until) or self.valid_until<self.issued_at):
            raise ValueError('Invalid external actuator support contract')


def resolve_actuator_catalog(probabilities, calibration, catalog, *, model_id,
        captured_at, available_at, valid_until, now, required_until=None,
        support_attestation=None, max_age=.2, allow_synthetic=False):
    """Use full catalog unless both temporal and external support checks pass."""
    c=_catalog(catalog);full=list(range(len(c)));fingerprint=catalog_fingerprint(c)
    result={'models':c,'applied_indices':full,'proposed_indices':full,'narrowed':False,
        'fallback':True,'reason':'full_catalog_default','external_physical_support_proved_by_code':False,
        'scope':'finite fixed-parameter catalog only; no hardware or future-motion guarantee'}
    values=(captured_at,available_at,valid_until,now,max_age)
    until=now if required_until is None else required_until
    if (not np.isfinite(np.asarray(values,float)).all() or not np.isfinite(until)
            or max_age<0 or available_at<captured_at or available_at>now
            or captured_at>now or now-captured_at>max_age or valid_until<until or until<now):
        result['reason']='stale_future_or_insufficient_horizon';return result
    if (calibration.get('model_id')!=model_id or calibration.get('catalog_fingerprint')!=fingerprint
            or calibration.get('kind')!='actuator_catalog_prediction_set'):
        result['reason']='calibration_identity_mismatch';return result
    if calibration.get('evidence_kind')!='measured_external' and not allow_synthetic:
        result['reason']='synthetic_calibration_not_deployment_evidence';return result
    p=_probabilities(probabilities,len(c))
    if len(p)!=1:raise ValueError('Resolve one current actuator estimate at a time')
    q=calibration.get('q')
    proposed=full if q is None else np.flatnonzero(1-p[0]<=float(q)+1e-12).tolist()
    result['proposed_indices']=proposed
    if not proposed:
        result['reason']='empty_statistical_catalog';return result
    if proposed==full:
        result['fallback']=False;result['reason']='full_catalog_selected';return result
    if not isinstance(support_attestation,ActuatorSupportAttestation):
        result['reason']='statistical_subset_lacks_physical_support';return result
    a=support_attestation
    if (a.catalog_fingerprint!=fingerprint or a.issued_at>now or a.valid_until<until
            or any(i>=len(c) for i in a.allowed_indices)
            or (a.evidence_kind!='measured_external' and not allow_synthetic)):
        result['reason']='unsupported_or_expired_physical_attestation';return result
    if not set(a.allowed_indices).issubset(proposed):
        result['reason']='prediction_excludes_attested_possible_model';return result
    result.update(models=tuple(c[i] for i in proposed),applied_indices=proposed,narrowed=True,
        fallback=False,reason='subset_contains_external_attested_support',
        support_evidence_id=a.evidence_id)
    return result


def calibrate_occupancy_residuals(corrected_centers, independent_true_centers,
        parent_ids, *, model_id, evidence_id, evidence_kind, coverage=.99,
        training_parent_ids=()):
    """Calibrate residual geometry after an external detector/correction model.

    Ground truth is used only here, on independent held-out calibration objects.
    Correlated frames from one scene must not be relabelled independent parents.
    The result is a statistical sphere, not proof of physical error support.
    """
    x=np.asarray(corrected_centers,float);y=np.asarray(independent_true_centers,float)
    if x.ndim!=2 or x.shape[1]!=3 or x.shape!=y.shape or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Paired corrected and independently measured true 3D centers required')
    ids=_identity(parent_ids,len(x));_evidence(evidence_kind)
    if not model_id or not evidence_id or set(ids)&set(map(str,training_parent_ids)):
        raise ValueError('Missing provenance or overlapping fit/calibration parents')
    q,rank=_quantile(np.linalg.norm(x-y,axis=1),coverage)
    return {'kind':'corrected_occupancy_residual','model_id':str(model_id),'evidence_id':str(evidence_id),
        'evidence_kind':evidence_kind,'coverage_target':float(coverage),'n':len(x),'rank':rank,
        'radius':q,'vacuous':q is None,'parent_ids':list(ids),
        'scope':'marginal corrected-center residual sphere under exchangeability; no deterministic support or object extent guarantee'}


@dataclass(frozen=True)
class TaskFrameTransform:
    source_frame: str
    task_frame: str
    map_revision: int
    transform: np.ndarray
    translation_error_bound: float
    rotation_error_bound_rad: float
    available_at: float
    valid_until: float
    evidence_id: str
    evidence_kind: str
    native_map_id: str = '0'

    def __post_init__(self):
        _evidence(self.evidence_kind)
        t=np.array(self.transform,float,copy=True)
        if (t.shape!=(4,4) or not np.isfinite(t).all()
                or not np.allclose(t[3],[0,0,0,1],atol=1e-10,rtol=0)
                or not np.allclose(t[:3,:3].T@t[:3,:3],np.eye(3),atol=1e-8,rtol=0)
                or not np.isclose(np.linalg.det(t[:3,:3]),1.,atol=1e-8,rtol=0)):
            raise ValueError('A finite proper rigid transform is required')
        if (not self.source_frame or not self.task_frame or not self.evidence_id or not str(self.native_map_id)
                or not isinstance(self.map_revision,(int,np.integer)) or self.map_revision<0
                or not np.isfinite(self.translation_error_bound+self.rotation_error_bound_rad+self.available_at+self.valid_until)
                or self.translation_error_bound<0 or not 0<=self.rotation_error_bound_rad<=math.pi
                or self.valid_until<self.available_at):
            raise ValueError('Invalid task-frame transform contract')
        t.setflags(write=False);object.__setattr__(self,'transform',t)


def corrected_occupancy_observation(center, extent_radius, calibration,
        transform:TaskFrameTransform, *, capture_id, captured_at, available_at,
        source_frame, map_revision, map_id, model_id, now, max_age=.2,
        physical_residual_bound=None, physical_support_evidence_id=None,
        physical_support_evidence_kind=None, allow_synthetic=False):
    """Turn externally corrected geometry into a task-frame observation.

    A statistical radius is always reported separately. A valid Observation for
    a deterministic guard is emitted only when an independent physical residual
    support is supplied. This function never receives online ground truth.
    """
    p=np.asarray(center,float)
    if p.shape!=(3,) or not np.isfinite(p).all() or not np.isfinite(extent_radius) or extent_radius<0:
        raise ValueError('Finite corrected center and nonnegative object extent required')
    result={'accepted':False,'observation':None,'reason':None,
        'statistical_residual_radius':calibration.get('radius'),
        'physical_support_proved_by_code':False,
        'scope':'external geometry/transform/support contract only; no detector or physical experiment is performed here'}
    if (not isinstance(transform,TaskFrameTransform)
            or not np.isfinite(np.asarray([captured_at,available_at,now,max_age],float)).all()
            or max_age<0 or available_at<captured_at or available_at>now or now-captured_at>max_age
            or transform.available_at>now or transform.valid_until<now):
        result['reason']='invalid_or_stale_time_contract';return result
    if (source_frame!=transform.source_frame or map_revision!=transform.map_revision
            or str(map_id)!=str(transform.native_map_id)
            or calibration.get('model_id')!=model_id or calibration.get('kind')!='corrected_occupancy_residual'):
        result['reason']='frame_revision_or_model_mismatch';return result
    if not allow_synthetic and (calibration.get('evidence_kind')!='measured_external'
            or transform.evidence_kind!='measured_external'):
        result['reason']='synthetic_fixture_not_deployment_evidence';return result
    task_center=transform.transform[:3,:3]@p+transform.transform[:3,3]
    transform_radius=transform.translation_error_bound+2*np.linalg.norm(p)*math.sin(transform.rotation_error_bound_rad/2)
    result.update(task_center=task_center.tolist(),transform_error_radius=float(transform_radius),
        task_frame=transform.task_frame,map_revision=int(map_revision),native_map_id=str(map_id))
    if (physical_residual_bound is None or not np.isfinite(physical_residual_bound)
            or physical_residual_bound<0 or not physical_support_evidence_id
            or physical_support_evidence_kind not in ('measured_external','synthetic_fixture')
            or (physical_support_evidence_kind!='measured_external' and not allow_synthetic)):
        result['reason']='statistical_radius_is_not_physical_support';return result
    radius=float(extent_radius+physical_residual_bound+transform_radius)
    observation=Observation(str(capture_id),float(captured_at),float(max(available_at,transform.available_at)),
        task_center,radius,valid=True)
    result.update(accepted=True,observation=observation,reason='external_physical_support_and_frame_valid',
        physical_error_radius=radius,physical_support_evidence_id=str(physical_support_evidence_id))
    return result
