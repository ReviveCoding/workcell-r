from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json, math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .actuator_qualification import (
        ActuatorCommandBinding, ActuatorEvidence, ActuatorQualificationDecision, FallbackActuatorBinding,
    )

@dataclass(frozen=True)
class PhysicalEnvelope:
    obstacle_speed: float
    obstacle_acceleration: float
    obstacle_z: float
    clearance_radius: float
    required_margin: float
    actuator_models: tuple[tuple[float,float], ...]
    sensor_support_inflation: float
    actuator_attestation_digest: str|None=None
    def __post_init__(self):
        if any(not math.isfinite(x) or x < 0 for x in (self.obstacle_speed,self.obstacle_acceleration,self.obstacle_z,self.clearance_radius,self.required_margin,self.sensor_support_inflation)):
            raise ValueError('invalid physical envelope')
        if not self.actuator_models or any(not math.isfinite(d) or d < 0 or not math.isfinite(a) or a <= 0
                                           for d, a in self.actuator_models):
            raise ValueError('invalid finite actuator catalog')
        if self.actuator_attestation_digest is not None and len(self.actuator_models) != 1:
            raise ValueError('continuous attestation requires one boundary model')
    @property
    def digest(self):
        fields={'v':self.obstacle_speed,'a':self.obstacle_acceleration,'z':self.obstacle_z,'r':self.clearance_radius,'m':self.required_margin,'act':self.actuator_models,'sensor':self.sensor_support_inflation}
        if self.actuator_attestation_digest is not None:
            fields['continuous_actuator_attestation'] = self.actuator_attestation_digest
        payload=json.dumps(fields,sort_keys=True,separators=(',',':'))
        return sha256(payload.encode()).hexdigest()

@dataclass(frozen=True)
class EvidenceContext:
    state: object
    map_epoch: str
    frame_epoch: str
    clock_epoch: str
    evidence_expires_at: float
    envelope_digest: str
    object_binding: str|None='synthetic-obstacle'
    actuator_evidence: ActuatorEvidence|None=None
    active_actuator_command: ActuatorCommandBinding|None=None

@dataclass(frozen=True)
class PermitLease:
    plan_hash: str
    envelope_digest: str
    map_epoch: str
    frame_epoch: str
    clock_epoch: str
    released_at: float
    release_deadline: float
    next_inspection_deadline: float
    fallback_issue_deadline: float
    evidence_expires_at: float
    lower_margin: float
    catalog_evaluated: int
    catalog_total: int
    actuator_decision: ActuatorQualificationDecision|None=None
    base_envelope_digest: str|None=None
    actuator_required_until: float|None=None
    context_evidence_expires_at: float|None=None
    fallback_actuator_binding: FallbackActuatorBinding|None=None

@dataclass(frozen=True)
class Reject:
    reason: str
    detail: str=''
    actuator_decision: ActuatorQualificationDecision|None=None

@dataclass(frozen=True)
class UtilityHint:
    expected_delay: float|None=None
    expected_deceleration: float|None=None
    provenance: str='utility_only'

@dataclass(frozen=True)
class GeometrySupport:
    role: str
    frame_epoch: str
    map_epoch: str
    physical_attested: bool
    expires_at: float
