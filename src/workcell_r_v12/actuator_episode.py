"""Full-episode actuator qualification for the reserved-time synthetic G2 fixture."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
from uuid import uuid4

from . import actuator_qualification as aq
from . import supervisor
from .contracts import EvidenceContext, PermitLease, PhysicalEnvelope
from .controller import guard_retreat_at
from .feasibility_v12 import CATALOG, SENSOR_INFLATION

FIXTURE_SUPPORT = aq.Region((0., 3.), (10., 50.), (0., 2.), (20., 27.), None)
FIXTURE_ENVELOPE = PhysicalEnvelope(4., 16., .08, .4, .005, CATALOG, SENSOR_INFLATION)


def fixture_mock_authority():
    # Independent software test vector. No measurement or model output enters this construction.
    p = aq.QualificationProvenance("synthetic-authority", "mock-plant", "mock-qualification-session",
        aq.fingerprint("independent simulator response-law test vector"), "mock-cal", "mock-procedure",
        "mock-v1", "synthetic-axis", "sim-clock", aq.FIXTURE, calibration_family="mock-cal-family")
    fast = aq.PhysicalActuatorAttestation("mock-fast", p, FIXTURE_SUPPORT, .04, 8., 0., 5., 8, 2, True)
    partial = replace(fast, identity="mock-partial", delay_upper_s=.06, deceleration_lower_m_s2=6.)
    expired = replace(fast, identity="mock-expired", valid_until_s=.1)
    registry = aq.TrustRegistry(frozenset(a.digest for a in (fast, partial, expired)))
    return fast, partial, expired, registry


def fixture_mock_runtime_evidence(binding, attestation_digest, *, observed_at=0., speed_m_s=.8):
    return aq.ActuatorEvidence(binding=binding, observation_id=f"{binding.command_id}/observation",
        calibration_family="mock-cal-family", software_version="mock-v1",
        frame_id="synthetic-axis", clock_id="sim-clock", attestation_digest=attestation_digest,
        condition=aq.OperatingCondition(1., 25., speed_m_s, 24., 1.), captured_at=observed_at,
        available_at=observed_at, valid_from=observed_at, valid_until=5.)


def make_fixture_arm(arm, *, runtime_update=None):
    """Create one rollout adapter. An optional host update supplies changed context at a tick or release."""
    fast, partial, expired, trust = fixture_mock_authority()
    cases = {
        "GLOBAL": None, "FAST_AUTH": fast, "PARTIAL_AUTH": partial,
        "FAST_STATISTICAL_ONLY": aq.StatisticalActuatorEstimate(.04, 8., .04, 8., "mock-statistical"),
        "FAST_EXPIRED": expired, "FAST_OUT_OF_SUPPORT": fast, "FAST_PROVENANCE_MISMATCH": fast,
    }
    if arm not in cases:
        raise ValueError(f"Unknown actuator fixture arm {arm!r}")
    return EpisodeActuatorAudit(arm, cases[arm], trust, runtime_update)


class EpisodeActuatorAudit:
    def __init__(self, arm, qualification, trust, runtime_update=None):
        self.arm = arm
        self.qualification = qualification
        self.trust = trust
        self.runtime_update = runtime_update

    def begin(self, session, config):
        base = FIXTURE_ENVELOPE
        if (config.obstacle_speed_bound, config.obstacle_acceleration_bound, config.obstacle_z_bound,
            config.radius, config.required_margin, config.horizon, config.task_deadline) != (
                base.obstacle_speed, base.obstacle_acceleration, base.obstacle_z, base.clearance_radius,
                base.required_margin, 5., 5.):
            raise ValueError("Actuator fixture requires the global G2 physical envelope and deadline")
        self.session = f"{session}/{uuid4().hex}"
        self.events = []
        self.last_permit = None
        self.invalidated = False

    def _context(self, stage, plan, now, state, cfg):
        command = aq.ActuatorCommandBinding("mock-plant", self.session,
                                            f"{self.session}/{len(self.events)}/{stage}")
        evidence = fixture_mock_runtime_evidence(command, getattr(self.qualification, "digest", ""),
            observed_at=now, speed_m_s=abs(float(plan.state(now)[1][2])))
        if self.arm == "FAST_OUT_OF_SUPPORT":
            evidence = replace(evidence, condition=replace(evidence.condition, load_kg=100.))
        elif self.arm == "FAST_PROVENANCE_MISMATCH":
            evidence = replace(evidence, calibration_family="other")
        # The geometry guard clips application to the trajectory horizon. Its static
        # fixture support also spans the final inspection/dispatch scheduling interval.
        expiry = cfg.horizon + 2*cfg.planning_budget_s + cfg.interval_s + max(d for d, _ in CATALOG)
        epoch = state.packets[-1].map_version if state.packets else "no-map"
        context = EvidenceContext(state, epoch, "synthetic-axis", "sim-clock", expiry,
                                  FIXTURE_ENVELOPE.digest, actuator_evidence=evidence,
                                  active_actuator_command=command)
        return self._update(stage, now, context)

    def _update(self, stage, now, context):
        return self.runtime_update(stage, now, context) if self.runtime_update else context

    def _record(self, stage, now, context, decision, plan, **details):
        ev = context.actuator_evidence
        latest = context.state.latest
        row = dict(stage=stage, at=float(now), state_at=context.state.now,
                   capture_id=latest.capture_id if latest else None,
                   captured_at=latest.captured_at if latest else None,
                   available_at=latest.available_at if latest else None,
                   map_epoch=context.map_epoch, frame_epoch=context.frame_epoch, clock_epoch=context.clock_epoch,
                   plan_hash=supervisor.plan_hash(plan), base_envelope_digest=context.envelope_digest,
                   command=asdict(context.active_actuator_command) if context.active_actuator_command else None,
                   evidence=asdict(ev) if ev else None, status=decision.status.value,
                   models=decision.models, catalog_source=decision.catalog_source,
                   attestation_digest=getattr(self.qualification, "digest", None), **details)
        self.events.append(row)
        return row

    def guard(self, stage, plan, now, state, cfg):
        context = self._context(stage, plan, now, state, cfg)
        lease, answer = supervisor.evaluate_with_guard(context, plan, now, cfg, FIXTURE_ENVELOPE,
            qualification=self.qualification, trust=self.trust, fixture=True,
            total_compute_budget=cfg.planning_budget_s, monitor_interval=cfg.interval_s)
        self._record(stage, now, context, lease.actuator_decision, plan,
                     allowed=answer["allowed"], reason=answer["reason"], catalog_evaluated=answer["catalog_evaluated"])
        if not isinstance(lease, PermitLease):
            return answer

        # On a reserved-time tick the obstacle snapshot is latched until the next
        # inspection. Re-read host identity, evidence and trust before dispatch.
        release = lease.released_at
        current = self._update("permit", release, context)
        valid = supervisor.permit_is_current(lease, current, plan, release,
                    qualification=self.qualification, trust=self.trust, fixture=True)
        prior = lease.actuator_decision
        decision = prior if valid else aq.ActuatorQualificationDecision(aq.Status.UNQUALIFIED)
        row = self._record("permit", release, current, decision, plan, allowed=valid,
                           reason="released" if valid else "PERMIT_INVALIDATED",
                           issued_status=prior.status.value, issued_models=prior.models,
                           issued_evidence_digest=context.actuator_evidence.digest if context.actuator_evidence else None,
                           issued_for=(context.active_actuator_command.command_id
                                       if context.active_actuator_command else None),
                           envelope_digest=lease.envelope_digest, expires_at=lease.evidence_expires_at,
                           inspection_deadline=lease.next_inspection_deadline,
                           fallback_issue_deadline=lease.fallback_issue_deadline)
        self.invalidated = not valid
        if valid:
            self.last_permit = row
            return answer
        return dict(answer, allowed=False, lower_margin=None, reason="PERMIT_INVALIDATED")

    def checkpoint(self, stage, plan, now, state, cfg, **details):
        """Inspect the immediate fallback at home or at retreat issue. Never veto a commanded retreat."""
        context = self._context(stage, plan, now, state, cfg)
        qualification = None if self.invalidated else self.qualification
        decision = supervisor.actuator_decision(context, plan, now, cfg, FIXTURE_ENVELOPE,
            qualification, self.trust, fixture=True, command_at=now)
        answer = guard_retreat_at(plan, now, context.state, replace(cfg, actuator_models=decision.models), now)
        self._record(stage, now, context, decision, plan, allowed=answer["allowed"], reason=answer["reason"],
                     catalog_evaluated=answer["catalog_evaluated"], **details)
        if stage == "retreat":
            self.events[-1]["prior_permit_command"] = self.last_permit["issued_for"]
            self.last_permit = None
        self.invalidated = False

    def summary(self, actual_delay, actual_deceleration):
        # Truth enters the audit only after control and trajectory scoring have finished.
        for row in self.events:
            envelope = replace(FIXTURE_ENVELOPE, actuator_models=row["models"])
            row["actual_breaches"] = supervisor.assumption_breach(envelope,
                actual_delay=actual_delay, actual_deceleration=actual_deceleration)
        return dict(arm=self.arm, status=aq.FIXTURE, qualification_status="BLOCKED_REAL_ACTUATOR_EVIDENCE",
                    attestation=asdict(self.qualification) if self.qualification else None,
                    stage_counts=dict(Counter(row["stage"] for row in self.events)),
                    decisions=len(self.events), events=self.events)
