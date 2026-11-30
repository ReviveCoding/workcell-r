"""Fail-closed task-frame lifecycle for externally measured online poses.

This module never estimates an external workcell transform from evaluation GT.
The caller is responsible for delivering a validated transform with provenance.
Native before/after map-counter agreement is only a conservative diagnostic.
The default gate additionally requires an atomic pose/map producer contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import csv
from pathlib import Path
import math
import numpy as np
from scipy.spatial.transform import Rotation


def _rigid(values):
    a=np.asarray(values,float)
    if a.size!=16: raise ValueError('A 4x4 transform is required')
    a=a.reshape(4,4)
    if not np.isfinite(a).all(): raise ValueError('Nonfinite transform')
    if not np.allclose(a[3],[0,0,0,1],atol=1e-8,rtol=0): raise ValueError('Invalid homogeneous row')
    r=a[:3,:3]
    if not np.allclose(r.T@r,np.eye(3),atol=1e-6,rtol=0) or abs(np.linalg.det(r)-1)>1e-6:
        raise ValueError('Transform must be rigid, not an arbitrary scale/shear')
    return a


@dataclass(frozen=True)
class Publication:
    source_id: str
    captured_at: float
    available_at: float
    state_ok: bool
    map_id_before: int
    revision_before: int
    map_id: int
    revision: int
    pose: tuple[float,...]
    atomic_pose_map: bool=False
    producer_evidence: str='native_before_after_counter_diagnostic'

    def __post_init__(self):
        if not self.source_id or not self.producer_evidence: raise ValueError('Publication provenance missing')
        if not all(math.isfinite(v) for v in (self.captured_at,self.available_at)):
            raise ValueError('Nonfinite time')
        if self.available_at<self.captured_at-1e-6: raise ValueError('Future capture')
        for x in (self.map_id_before,self.revision_before,self.map_id,self.revision):
            if not isinstance(x,(int,np.integer)) or isinstance(x,bool): raise ValueError('Map keys must be integers')
        _rigid(self.pose)

    @property
    def snapshot_unchanged(self):
        return self.map_id_before==self.map_id and self.revision_before==self.revision


@dataclass(frozen=True)
class FrameBinding:
    task_frame: str
    epoch: int
    map_id: int
    revision: int
    reference_source_id: str
    validated_at: float
    expires_at: float
    task_from_map: tuple[float,...]
    evidence_id: str
    evidence_kind: str

    def __post_init__(self):
        if not self.task_frame or not self.reference_source_id or not self.evidence_id:
            raise ValueError('External frame-binding provenance is required')
        if self.evidence_kind not in ('external_fiducial','calibrated_workcell_anchor','independent_registration'):
            raise ValueError('Binding must use independent external registration, never evaluation GT or automatic identity')
        if not all(math.isfinite(v) for v in (self.validated_at,self.expires_at)) or self.expires_at<=self.validated_at:
            raise ValueError('Invalid binding validity period')
        if not isinstance(self.epoch,int) or self.epoch<1: raise ValueError('Invalid lifecycle epoch')
        _rigid(self.task_from_map)


class TaskFrameGate:
    """Revoke permissions on state, age, map or binding validity changes.

    A fresh OK pose alone cannot revive a revoked task-frame binding. Calling
    bind() requires an independently established transform for the current epoch.
    require_atomic=False is an explicit diagnostic mode, not physical authorization.
    """
    def __init__(self, freshness_s=.2, *, require_atomic=True):
        if not math.isfinite(freshness_s) or freshness_s<=0: raise ValueError('Invalid freshness limit')
        self.freshness_s=float(freshness_s);self.require_atomic=bool(require_atomic)
        self.latest:Optional[Publication]=None;self.binding:Optional[FrameBinding]=None
        self.epoch=0;self.last_now=-math.inf;self.events=[];self._blocked_reason='no_publication'

    def _revoke(self,reason,now,*,force=False):
        if force or self.binding is not None or self._blocked_reason!=reason:
            self.epoch+=1
            self.events.append({'at':float(now),'event':'binding_revoked','reason':reason,'epoch':self.epoch})
        self.binding=None;self._blocked_reason=reason

    def observe(self,p:Publication,now=None):
        now=p.available_at if now is None else float(now)
        if not math.isfinite(now) or now<p.available_at-1e-9 or now<self.last_now:
            raise ValueError('Future or nonmonotone publication consumption')
        prior=self.latest
        if prior is not None:
            if p.available_at<prior.available_at or p.captured_at<=prior.captured_at or p.source_id==prior.source_id:
                raise ValueError('Publication order or identity violation')
        self.latest=p;self.last_now=now
        if prior is None:
            self._revoke('task_frame_unbound',now,force=True)
        elif (p.map_id,p.revision)!=(prior.map_id,prior.revision):
            self._revoke('map_identity_or_revision_changed',now,force=True)
        if not p.state_ok:self._revoke('tracking_invalid',now)
        elif not p.snapshot_unchanged:self._revoke('map_snapshot_changed_during_tracking',now)
        elif self.require_atomic and not p.atomic_pose_map:self._revoke('atomic_pose_map_unproven',now)
        elif now-p.captured_at>self.freshness_s:self._revoke('stale_capture',now)
        return self.decision(now)

    def bind(self,b:FrameBinding,now):
        now=float(now);p=self.latest
        if not math.isfinite(now) or now<self.last_now:raise ValueError('Nonmonotone binding time')
        if p is None:raise ValueError('No source publication for registration')
        if b.validated_at<p.available_at-1e-9 or b.validated_at>now or b.expires_at<=now:
            raise ValueError('Future, pre-source or expired registration')
        if (b.epoch,b.map_id,b.revision,b.reference_source_id)!=(self.epoch,p.map_id,p.revision,p.source_id):
            raise ValueError('Registration does not match the current lifecycle and publication')
        if not p.state_ok or not p.snapshot_unchanged or now-p.captured_at>self.freshness_s:
            raise ValueError('Cannot bind an invalid, stale or changing-map pose')
        if self.require_atomic and not p.atomic_pose_map:raise ValueError('Atomic pose/map association unproven')
        self.binding=b;self.last_now=now;self._blocked_reason=None
        self.events.append({'at':now,'event':'external_binding_accepted','epoch':self.epoch,'evidence_id':b.evidence_id})
        return self.decision(now)

    def decision(self,now):
        now=float(now)
        if not math.isfinite(now) or now<self.last_now:raise ValueError('Nonmonotone decision time')
        self.last_now=now;p=self.latest
        reason=None
        if p is None:reason='no_publication'
        elif p.available_at>now:reason='not_yet_available'
        elif not p.state_ok:reason='tracking_invalid'
        elif not p.snapshot_unchanged:reason='map_snapshot_changed_during_tracking'
        elif self.require_atomic and not p.atomic_pose_map:reason='atomic_pose_map_unproven'
        elif now-p.captured_at>self.freshness_s:reason='stale_capture'
        elif self.binding is None:reason=self._blocked_reason or 'task_frame_unbound'
        elif now>=self.binding.expires_at:reason='external_binding_expired'
        if reason and self.binding is not None:self._revoke(reason,now)
        if reason:return {'ready':False,'reason':reason,'epoch':self.epoch,'source_id':p.source_id if p else None,'at':now,
                          'captured_at':None if p is None else p.captured_at,
                          'capture_age_s':None if p is None else now-p.captured_at,'task_pose':None,
                          'atomic_pose_map':False if p is None else p.atomic_pose_map}
        transformed=_rigid(self.binding.task_from_map)@_rigid(p.pose)
        return {'ready':True,'reason':'external_task_frame_current','epoch':self.epoch,'source_id':p.source_id,'at':now,
                'captured_at':p.captured_at,
                'capture_age_s':now-p.captured_at,'task_pose':transformed.tolist(),'task_frame':self.binding.task_frame,
                'binding_evidence_id':self.binding.evidence_id,'atomic_pose_map':p.atomic_pose_map,
                'scope':'atomic_producer_contract_and_external_registration' if self.require_atomic else 'diagnostic_snapshot_only'}


def read_online(path,capture_origin):
    """Import only measured native online.csv; never final pose or GT files."""
    path=Path(path)
    if path.name!='online.csv':raise ValueError('Only native online.csv is accepted')
    with path.open() as f:rows=list(csv.DictReader(f))
    result=[];seen=set()
    required={'input_index','rgb_timestamp','depth_timestamp','release_s','start_s','availability_s','age_s',
              'state','map_id_before','map_revision_before','map_id_after','map_revision_after','tx','ty','tz','qx','qy','qz','qw'}
    for row in rows:
        if not required.issubset(row):raise ValueError('Missing native publication fields')
        a={k:float(row[k]) for k in required}
        if not all(math.isfinite(v) for v in a.values()):raise ValueError('Nonfinite native field')
        i=int(a['input_index'])
        if i!=a['input_index'] or i in seen:raise ValueError('Duplicate or noninteger index')
        seen.add(i)
        capture=a['rgb_timestamp']-capture_origin;available=a['availability_s']
        ready=max(a['rgb_timestamp'],a['depth_timestamp'])-capture_origin
        if abs(ready-a['release_s'])>1e-6 or a['start_s']<ready-1e-6 or available<a['start_s']:
            raise ValueError('Future input or invalid publication timing')
        if abs((available-capture)-a['age_s'])>1e-6:raise ValueError('Capture age was changed')
        for k in ('state','map_id_before','map_revision_before','map_id_after','map_revision_after'):
            if a[k]!=int(a[k]):raise ValueError('Noninteger state/map identity')
        p=np.eye(4);p[:3,:3]=Rotation.from_quat([a[k] for k in ('qx','qy','qz','qw')]).as_matrix()
        p[:3,3]=[a[k] for k in ('tx','ty','tz')]
        pub=Publication(f'rgbd:{i}',capture,available,a['state']==2,int(a['map_id_before']),int(a['map_revision_before']),
                        int(a['map_id_after']),int(a['map_revision_after']),tuple(p.ravel()),False)
        if result and (pub.available_at<result[-1].available_at or pub.captured_at<=result[-1].captured_at):
            raise ValueError('Noncausal native publication order')
        result.append(pub)
    return result


def recovery_metrics(publications,restored_at,*,freshness_s=.2,task_decisions=None):
    """First recovered publication; None plus a censor flag when unobserved."""
    if not math.isfinite(restored_at) or freshness_s<=0:raise ValueError('Invalid recovery parameters')
    pubs=list(publications)
    recovered=[p for p in pubs if p.captured_at>=restored_at and p.state_ok]
    fresh=[p for p in recovered if p.available_at-p.captured_at<=freshness_s]
    stable=[p for p in fresh if p.snapshot_unchanged]
    task=[x for x in (task_decisions or []) if x.get('ready') and x.get('captured_at',-math.inf)>=restored_at]
    def first(rows):return None if not rows else rows[0].available_at-restored_at
    return {'restored_sensor_time_s':restored_at,'post_restoration_ok_publications':len(recovered),
        'post_restoration_fresh_ok_publications':len(fresh),'post_restoration_fresh_snapshot_unchanged_publications':len(stable),
        'first_ok_delay_s':first(recovered),'first_fresh_ok_delay_s':first(fresh),'first_fresh_snapshot_unchanged_delay_s':first(stable),
        'first_ok_capture_age_s':None if not recovered else recovered[0].available_at-recovered[0].captured_at,
        'fresh_recovery_right_censored':not bool(fresh),'fresh_stable_recovery_right_censored':not bool(stable),
        'observed_until_publication_s':max((p.available_at for p in pubs),default=None),
        'last_input_capture_s':max((p.captured_at for p in pubs),default=None),
        'task_frame_ready_delay_s':None if not task else task[0]['at']-restored_at,
        'task_frame_ready_observed':bool(task),'external_binding_data_present':task_decisions is not None,
        'scope':'publication recovery, not sustained recovery or physical control; no automatic task-frame registration'}
