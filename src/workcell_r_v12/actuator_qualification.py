"""Track B evidence contracts for the one-dimensional v0.12 retreat model."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import hashlib
import json
import math
import re

import numpy as np

from .feasibility_v12 import CATALOG
from .specialty import BrakeMeasurement, validate_session_splits

FIXTURE = "SYNTHETIC_FIXTURE_ONLY"
REAL = "measured_external"
LAW = "workcell-v12-vertical-fixed-parameter-retreat-v1"
UNITS = ("s", "m", "m/s", "kg", "degC", "V", "A")
COMMANDS = ("BRAKE", "RETREAT")


def fingerprint(value):
    def scalar(number):
        if isinstance(number, np.floating):
            return float(number)
        if isinstance(number, np.integer):
            return int(number)
        raise TypeError(f"Unsupported fingerprint value: {type(number).__name__}")

    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False, default=scalar).encode()).hexdigest()


def identified(*values):
    return all(isinstance(v, str) and v.strip() for v in values)


def finite(*values):
    return all(isinstance(v, (float, int, np.floating, np.integer)) and not isinstance(v, bool)
               and math.isfinite(v) for v in values)


@dataclass(frozen=True)
class OperatingCondition:
    load_kg: float
    temperature_c: float
    speed_m_s: float
    voltage_v: float | None
    current_a: float | None

    def valid(self):
        return (finite(self.load_kg, self.temperature_c, self.speed_m_s)
                and self.load_kg >= 0 and self.speed_m_s >= 0 and self.temperature_c >= -273.15
                and (self.voltage_v is None or finite(self.voltage_v) and self.voltage_v > 0)
                and (self.current_a is None or finite(self.current_a)))


@dataclass(frozen=True)
class Region:
    """A missing electrical range explicitly declares an unrestricted axis."""
    load_kg: tuple
    temperature_c: tuple
    speed_m_s: tuple
    voltage_v: tuple | None
    current_a: tuple | None

    def contains(self, condition):
        if not isinstance(condition, OperatingCondition) or not condition.valid():
            return False
        for name, limits in asdict(self).items():
            if limits is None and name in ("voltage_v", "current_a"):
                continue
            value = getattr(condition, name)
            if (not isinstance(limits, tuple) or len(limits) != 2 or not finite(*limits)
                    or value is None or not limits[0] <= value <= limits[1]):
                return False
        return True


@dataclass(frozen=True)
class TrajectorySample:
    time_s: float
    position_m: float | None
    velocity_m_s: float | None


@dataclass(frozen=True)
class ActuatorMeasurement:
    """One commanded stop on a calibrated scalar axis. BrakeMeasurement owns its timestamps and target."""
    stop: BrakeMeasurement
    device_id: str
    receipt_s: float | None
    application_s: float
    initial_position_m: float
    initial_velocity_m_s: float
    voltage_v: float | None
    current_a: float | None
    requested_command: str
    samples: tuple[TrajectorySample, ...]
    calibration_id: str
    frame_id: str
    command_clock: str
    trajectory_clock: str
    quality: str
    units: tuple = UNITS

    @property
    def condition(self):
        s = self.stop
        return OperatingCondition(s.load_kg, s.temperature_c, s.initial_speed_m_s,
                                  self.voltage_v, self.current_a)

    def validate(self, max_gap_s):
        s = self.stop
        if not isinstance(s, BrakeMeasurement) or not identified(
                self.device_id, s.session_id, s.sample_id, s.parent_id, s.evidence_id,
                self.calibration_id, self.frame_id, self.command_clock):
            raise ValueError("Missing measurement identity")
        if (self.command_clock != self.trajectory_clock or self.units != UNITS or self.quality != "OK"
                or self.requested_command not in COMMANDS or not self.condition.valid()
                or not finite(self.initial_position_m, self.initial_velocity_m_s, max_gap_s)
                or max_gap_s <= 0 or abs(self.initial_velocity_m_s) != s.initial_speed_m_s):
            raise ValueError("Invalid measurement metadata, condition, units, clock or initial state")
        if not finite(self.application_s) or not s.command_at <= self.application_s <= s.brake_onset_at:
            raise ValueError("Invalid command application time")
        if self.receipt_s is not None and (not finite(self.receipt_s)
                or not s.command_at <= self.receipt_s <= self.application_s):
            raise ValueError("Invalid command receipt time")
        if (not isinstance(self.samples, tuple) or len(self.samples) < 3
                or any(not isinstance(p, TrajectorySample) for p in self.samples)):
            raise ValueError("Insufficient trajectory samples")
        if self.samples[0].time_s != s.brake_onset_at or self.samples[-1].time_s != s.stopped_at:
            raise ValueError("Trajectory must span application through stop")
        if s.final_speed_m_s != 0:
            raise ValueError("Incomplete braking trajectory")
        for p in self.samples:
            if not finite(p.time_s) or (p.position_m is None and p.velocity_m_s is None):
                raise ValueError("Missing trajectory data")
            if any(not finite(v) for v in (p.position_m, p.velocity_m_s) if v is not None):
                raise ValueError("Nonfinite trajectory")
        if any(not 0 < b.time_s-a.time_s <= max_gap_s for a, b in zip(self.samples, self.samples[1:])):
            raise ValueError("Nonmonotone or under-resolved trajectory")
        if not any(all(getattr(p, field) is not None for p in self.samples)
                   for field in ("position_m", "velocity_m_s")):
            raise ValueError("A resolved position or velocity channel must span the stop")
        for p, speed in ((self.samples[0], s.initial_speed_m_s), (self.samples[-1], s.final_speed_m_s)):
            if p.velocity_m_s is not None and not math.isclose(abs(p.velocity_m_s), speed, abs_tol=1e-8):
                raise ValueError("Velocity sample conflicts with declared braking target")


def validate_measurements(splits, *, max_gap_s):
    owners, sessions, commands = {}, {}, set()
    kinds = set()
    for stage, records in splits.items():
        for record in records:
            if not isinstance(record, ActuatorMeasurement):
                raise ValueError("Typed actuator measurement required")
            record.validate(max_gap_s)
            device, s = record.device_id, record.stop
            kinds.add(s.evidence_kind)
            if owners.setdefault(device, stage) != stage or sessions.setdefault(s.session_id, device) != device:
                raise ValueError("Device split leakage or ambiguous session identity")
            if s.sample_id in commands:
                raise ValueError("Reused command identity")
            commands.add(s.sample_id)
    if not commands:
        raise ValueError("Empty measurement set")
    if len(kinds) != 1:
        raise ValueError("Mixed synthetic and measured evidence")
    counts = validate_session_splits({k: [r.stop for r in rows] for k, rows in splits.items()})
    return dict(**counts, devices=len(owners), dataset_digest=fingerprint(
        [asdict(r) for r in sorted((r for rows in splits.values() for r in rows), key=lambda r:r.stop.sample_id)]))


class Status(StrEnum):
    QUALIFIED = "QUALIFIED"
    UNQUALIFIED = "UNQUALIFIED"
    OUT_OF_SUPPORT = "OUT_OF_SUPPORT"
    EXPIRED = "EXPIRED"
    PROVENANCE_MISMATCH = "PROVENANCE_MISMATCH"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    INVALID_MEASUREMENT = "INVALID_MEASUREMENT"
    STATISTICAL_ONLY = "STATISTICAL_ONLY"


@dataclass(frozen=True)
class StatisticalActuatorEstimate:
    delay_prediction_s: float
    deceleration_prediction_m_s2: float
    delay_upper_s: float
    deceleration_lower_m_s2: float
    model_id: str


@dataclass(frozen=True)
class QualificationProvenance:
    """Reviewed qualification run and its pinned equipment compatibility contract."""
    authority: str
    device_id: str
    session_id: str
    dataset_digest: str
    calibration_id: str
    procedure_id: str
    software_version: str
    frame_id: str
    clock_id: str
    evidence_kind: str
    calibration_family: str
    plant_model: str = LAW
    device_class: str | None = None
    compatible_software_versions: tuple[str, ...] = ()

    @property
    def digest(self):
        return fingerprint(asdict(self))

    def valid(self, fixture):
        return (identified(self.authority, self.device_id, self.session_id, self.dataset_digest,
                           self.calibration_id, self.calibration_family, self.procedure_id,
                           self.software_version, self.frame_id, self.clock_id)
                and re.fullmatch("[0-9a-f]{64}", self.dataset_digest) is not None
                and (self.device_class is None or identified(self.device_class))
                and isinstance(self.compatible_software_versions, tuple)
                and identified(*self.compatible_software_versions)
                and self.evidence_kind == (FIXTURE if fixture else REAL) and self.plant_model == LAW)


@dataclass(frozen=True)
class PhysicalActuatorAttestation:
    identity: str
    provenance: QualificationProvenance
    region: Region
    delay_upper_s: float
    deceleration_lower_m_s2: float
    valid_from_s: float
    valid_until_s: float
    sample_count: int
    session_count: int
    authorized: bool
    revocation_reason: str | None = None

    @property
    def digest(self):
        return fingerprint(asdict(self))


@dataclass(frozen=True)
class ActuatorCommandBinding:
    """The host's active equipment and command in a runtime session."""
    device_id: str
    runtime_session_id: str
    command_id: str
    device_class: str | None = None

    def valid(self):
        return (identified(self.device_id, self.runtime_session_id, self.command_id)
                and (self.device_class is None or identified(self.device_class)))


@dataclass(frozen=True)
class ActuatorEvidence:
    """One identified runtime observation with a validity interval on its acquisition clock."""
    binding: ActuatorCommandBinding
    observation_id: str
    calibration_family: str
    software_version: str
    frame_id: str
    clock_id: str
    attestation_digest: str
    condition: OperatingCondition
    captured_at: float
    available_at: float
    valid_from: float
    valid_until: float
    quality: str = "OK"

    def compatible(self, p: QualificationProvenance, active: ActuatorCommandBinding | None):
        if (not isinstance(active, ActuatorCommandBinding) or not isinstance(self.binding, ActuatorCommandBinding)
                or not self.binding.valid()
                or self.binding != active or not identified(self.observation_id, self.attestation_digest)):
            return False
        device_matches = (self.binding.device_id == p.device_id if p.device_class is None
                          else self.binding.device_class == p.device_class)
        return (device_matches and self.calibration_family == p.calibration_family
                and self.software_version in (p.software_version, *p.compatible_software_versions)
                and (self.frame_id, self.clock_id) == (p.frame_id, p.clock_id))

    @property
    def digest(self):
        return fingerprint(asdict(self))


@dataclass(frozen=True)
class TrustRegistry:
    """Provisioned externally after physical review. No statistical or measurement ingestion API issues pins."""
    approved_digests: frozenset[str] = frozenset()
    revoked_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ActuatorQualificationDecision:
    status: Status
    models: tuple = CATALOG
    attestation_id: str | None = None
    attestation_digest: str | None = None
    valid_until: float | None = None
    evidence_kind: str | None = None
    runtime_evidence_digest: str | None = None

    @property
    def catalog_source(self):
        return "authorized_boundary" if self.status == Status.QUALIFIED else "global"


@dataclass(frozen=True)
class FallbackActuatorBinding:
    """Inputs to a global permit when the host also supplied an actuator context."""
    active_command: ActuatorCommandBinding | None
    evidence: ActuatorEvidence | None
    attestation: PhysicalActuatorAttestation | None
    evidence_status: Status


def resolve(attestation, evidence, trust, now, until, *, active_binding=None, fixture=False):
    fallback = ActuatorQualificationDecision
    if isinstance(attestation, StatisticalActuatorEstimate):
        return fallback(Status.STATISTICAL_ONLY)
    if not isinstance(attestation, PhysicalActuatorAttestation):
        return fallback(Status.UNQUALIFIED)
    a = attestation
    if (a.authorized is not True or a.revocation_reason is not None or not isinstance(trust, TrustRegistry)
            or a.identity in trust.revoked_ids):
        return fallback(Status.UNQUALIFIED)
    if not isinstance(evidence, ActuatorEvidence) or evidence.quality != "OK":
        return fallback(Status.INVALID_MEASUREMENT)
    if not isinstance(evidence.condition, OperatingCondition) or not evidence.condition.valid():
        return fallback(Status.INVALID_MEASUREMENT)
    p = a.provenance
    if (not isinstance(p, QualificationProvenance) or not identified(a.identity) or not p.valid(fixture)
            or not evidence.compatible(p, active_binding)):
        return fallback(Status.PROVENANCE_MISMATCH)
    if (type(a.sample_count) is not int or type(a.session_count) is not int or
            not 0 < a.session_count <= a.sample_count or
            not finite(a.delay_upper_s, a.deceleration_lower_m_s2) or
            a.delay_upper_s < 0 or a.deceleration_lower_m_s2 <= 0):
        return fallback(Status.INSUFFICIENT_EVIDENCE)
    if (not finite(now, until, a.valid_from_s, a.valid_until_s, evidence.captured_at,
                   evidence.available_at, evidence.valid_from, evidence.valid_until)
            or not a.valid_from_s <= now <= until <= a.valid_until_s
            or not evidence.captured_at <= evidence.available_at <= now
            or not evidence.valid_from <= now <= until <= evidence.valid_until):
        return fallback(Status.EXPIRED)
    if not isinstance(a.region, Region) or not a.region.contains(evidence.condition):
        return fallback(Status.OUT_OF_SUPPORT)
    digest = a.digest
    if digest != evidence.attestation_digest or digest not in trust.approved_digests:
        return fallback(Status.PROVENANCE_MISMATCH)
    return fallback(Status.QUALIFIED, ((float(a.delay_upper_s), float(a.deceleration_lower_m_s2)),),
                    a.identity, digest, min(a.valid_until_s, evidence.valid_until), p.evidence_kind,
                    evidence.digest)


def covers_continuous_retreat(plan, now, cfg, decision, *, command_at=None):
    """Sufficient vertical comparison certificate. See experiments/ACTUATOR_QUALIFICATION.md."""
    delay, accel = decision.models[0]
    begin = now + 2*cfg.planning_budget_s + cfg.interval_s if command_at is None else command_at
    end = begin + delay
    if not plan.knots[0] <= now <= begin <= end <= min(cfg.horizon, plan.knots[-1]):
        return False
    if np.any(plan.positions[:, :2]) or np.any(plan.velocities[:, :2]) or np.any(plan.accelerations[:, :2]):
        return False
    first = min(plan.accelerations.shape[0]-1, int(np.searchsorted(plan.knots, begin, side="right")-1))
    last = min(plan.accelerations.shape[0]-1, int(np.searchsorted(plan.knots, end, side="right")-1))
    # One affine segment rules out changes in velocity during the application window.
    if first != last or plan.accelerations[first, 2] != 0:
        return False
    p, v, _ = plan.state(end)
    z, speed = float(p[2]), float(v[2])
    protected = cfg.obstacle_z_bound + cfg.radius + cfg.required_margin
    nadir = z - speed**2/(2*accel)
    return (speed <= 0 and plan.state(begin)[0][2] <= cfg.home_z and
            nadir > cfg.obstacle_z_bound + 1e-9 and
            (nadir + cfg.home_z)/2 > protected + 1e-9)
