from __future__ import annotations
from dataclasses import replace
import hashlib, math
from .contracts import PhysicalEnvelope,EvidenceContext,PermitLease,Reject,UtilityHint,GeometrySupport
from .controller import guard_candidate
from .actuator_qualification import (
    ActuatorQualificationDecision, FallbackActuatorBinding, PhysicalActuatorAttestation,
    Status, TrustRegistry, covers_continuous_retreat, finite, resolve,
)


def plan_hash(plan):
    h=hashlib.sha256()
    for arr in (plan.knots,plan.positions,plan.velocities,plan.accelerations):h.update(arr.tobytes())
    return h.hexdigest()


def assumption_breach(envelope:PhysicalEnvelope, *, actual_speed=None, actual_acceleration=None, actual_delay=None, actual_deceleration=None):
    reasons=[]
    if actual_speed is not None and actual_speed>envelope.obstacle_speed+1e-12: reasons.append('obstacle_speed')
    if actual_acceleration is not None and actual_acceleration>envelope.obstacle_acceleration+1e-12: reasons.append('obstacle_acceleration')
    if actual_delay is not None or actual_deceleration is not None:
        # One model must cover both coordinates. An attested envelope has one continuous boundary.
        covered = (finite(actual_delay, actual_deceleration) and actual_delay >= 0 and
                   any(actual_delay <= delay and actual_deceleration >= decel
                       for delay, decel in envelope.actuator_models))
        if not covered: reasons.append('actuator_outside_catalog')
    return tuple(reasons)


def _resolve_context(context, qualification, trust, now, until, fixture):
    evidence = context.actuator_evidence
    decision = resolve(qualification, evidence, trust, now, until,
                       active_binding=context.active_actuator_command, fixture=fixture)
    if (decision.status == Status.QUALIFIED and
            (evidence.frame_id, evidence.clock_id) != (context.frame_epoch, context.clock_epoch)):
        return ActuatorQualificationDecision(Status.PROVENANCE_MISMATCH)
    return decision


def _fallback_binding(context, qualification, evidence_status):
    attestation = qualification if isinstance(qualification, PhysicalActuatorAttestation) else None
    if attestation is None and context.active_actuator_command is None and context.actuator_evidence is None:
        return None
    return FallbackActuatorBinding(context.active_actuator_command, context.actuator_evidence,
                                   attestation, evidence_status)


def permit_is_current(lease, context, plan, now, *, qualification=None, trust=TrustRegistry(),
                      fixture=False):
    if not isinstance(lease, PermitLease) or lease.actuator_decision is None:
        return False
    prior_context_expiry = lease.context_evidence_expires_at
    if (not math.isfinite(context.evidence_expires_at) or not context.state.now <= now
            or context.evidence_expires_at < (lease.evidence_expires_at if prior_context_expiry is None
                                              else prior_context_expiry)
            or not lease.released_at <= now <= min(lease.next_inspection_deadline, lease.evidence_expires_at,
                                            context.evidence_expires_at)
            or not context.state.valid or lease.base_envelope_digest != context.envelope_digest
            or (lease.map_epoch, lease.frame_epoch, lease.clock_epoch) !=
            (context.map_epoch, context.frame_epoch, context.clock_epoch) or lease.plan_hash != plan_hash(plan)):
        return False
    prior = lease.actuator_decision
    current = _resolve_context(context, qualification, trust, now, lease.actuator_required_until, fixture)
    if prior.status != Status.QUALIFIED:
        return lease.fallback_actuator_binding == _fallback_binding(context, qualification, current.status)
    return current == prior


def _decision_for_plan(context, plan, now, config, envelope, qualification, decision,
                       total_compute_budget, monitor_interval, dispatch_jitter, command_at=None):
    application = now + 2*total_compute_budget + monitor_interval if command_at is None else command_at
    if decision.status == Status.QUALIFIED:
        if (dispatch_jitter != 0 or config.planning_budget_s != total_compute_budget
              or config.interval_s != monitor_interval or context.state.slab_bound != envelope.obstacle_z
              or (config.obstacle_z_bound, config.radius, config.required_margin) !=
                 (envelope.obstacle_z, envelope.clearance_radius, envelope.required_margin)
              or context.envelope_digest != envelope.digest or not context.state.valid
              or context.state.now != now or not covers_continuous_retreat(
                  plan, now, config, decision, command_at=application)
              or not qualification.region.contains(replace(context.actuator_evidence.condition,
                  speed_m_s=abs(float(plan.state(application)[1][2]))))):
            decision = ActuatorQualificationDecision(Status.OUT_OF_SUPPORT)
    return decision


def actuator_decision(context, plan, now, config, envelope, qualification, trust, *, fixture, command_at):
    evidence = _resolve_context(context, qualification, trust, now, config.horizon, fixture)
    return _decision_for_plan(context, plan, now, config, envelope, qualification, evidence,
                              config.planning_budget_s, config.interval_s, 0., command_at)


def _effective(base, decision):
    return replace(base, actuator_models=decision.models, actuator_attestation_digest=decision.attestation_digest)


def evaluate(context:EvidenceContext, plan, now, config, envelope:PhysicalEnvelope, **options):
    return evaluate_with_guard(context, plan, now, config, envelope, **options)[0]


def evaluate_with_guard(context:EvidenceContext, plan, now, config, envelope:PhysicalEnvelope, *, expected_plan_hash=None,
             total_compute_budget=.02, monitor_interval=.1, dispatch_jitter=0., evidence_required_until=None,
             qualification=None, trust=TrustRegistry(), fixture=False, expected_lease=None):
    """Return the verdict and the physical guard record from the same evaluation."""
    # Evidence must cover the entire possible fallback, up to the model horizon.
    evidence_decision = _resolve_context(context, qualification, trust, now, config.horizon, fixture)
    decision = _decision_for_plan(context, plan, now, config, envelope, qualification, evidence_decision,
                                  total_compute_budget, monitor_interval, dispatch_jitter)
    def reject(reason, detail=''):
        return Reject(reason, detail, decision), {
            'allowed':False, 'lower_margin':None, 'reason':detail or reason, 'actuator_bounds':[],
            'cells':0, 'refined_cells':0, 'catalog_evaluated':0,
            'catalog_total':len(decision.models), 'exhaustive':False}
    if context.envelope_digest != envelope.digest: return reject('ENVELOPE_HASH_MISMATCH')
    if (envelope.obstacle_z, envelope.clearance_radius, envelope.required_margin,
        envelope.obstacle_speed, envelope.obstacle_acceleration) != (
            config.obstacle_z_bound, config.radius, config.required_margin,
            config.obstacle_speed_bound, config.obstacle_acceleration_bound):
        return reject('PHYSICAL_CONFIG_MISMATCH')
    if not context.state.valid: return reject('INVALID_STATE',context.state.reason)
    if (context.state.speed_bound, context.state.acceleration_bound, context.state.slab_bound) != (
            envelope.obstacle_speed, envelope.obstacle_acceleration, envelope.obstacle_z):
        return reject('PHYSICAL_STATE_MISMATCH')
    if (dispatch_jitter != 0 or monitor_interval != config.interval_s or
            total_compute_budget != config.planning_budget_s):
        return reject('GUARD_TIMING_MISMATCH')
    if not context.map_epoch or not context.frame_epoch or not context.clock_epoch: return reject('PROVENANCE_INCOMPLETE')
    if expected_lease is not None and not permit_is_current(expected_lease, context, plan, now,
            qualification=qualification, trust=trust, fixture=fixture):
        return reject('PERMIT_INVALIDATED')
    ph=plan_hash(plan)
    if expected_plan_hash is not None and expected_plan_hash!=ph: return reject('PLAN_HASH_MISMATCH')
    effective = _effective(envelope, decision)
    deadline = now+2*total_compute_budget+monitor_interval+dispatch_jitter+max(d for d,_ in decision.models)
    if evidence_required_until is not None:
        deadline = max(deadline, evidence_required_until)
    if not math.isfinite(context.evidence_expires_at) or context.evidence_expires_at+1e-12<deadline:
        return reject('EVIDENCE_EXPIRES_BEFORE_BACKUP')
    ans=guard_candidate(plan,now,context.state,replace(config, actuator_models=decision.models),adaptive=True)
    if not ans['allowed']: return Reject(ans['reason'], '', decision), ans
    release_deadline=now+total_compute_budget
    next_deadline=release_deadline+monitor_interval
    fallback_issue=next_deadline+total_compute_budget+dispatch_jitter
    expiry = context.evidence_expires_at
    margin = float(ans['lower_margin'])
    fallback_binding = None
    if decision.status == Status.QUALIFIED:
        expiry = min(expiry, decision.valid_until)
        margin = min(margin, config.required_margin)  # The continuous cover certifies the threshold.
    else:
        fallback_binding = _fallback_binding(context, qualification, evidence_decision.status)
    lease = PermitLease(ph,effective.digest,context.map_epoch,context.frame_epoch,context.clock_epoch,
        release_deadline,release_deadline,next_deadline,fallback_issue,expiry,margin,int(ans['catalog_evaluated']),
        int(ans['catalog_total']), decision, envelope.digest, config.horizon, context.evidence_expires_at,
        fallback_binding)
    if decision.status == Status.QUALIFIED:
        ans = dict(ans, lower_margin=margin, lower_margin_scope='certified_continuous_threshold')
    return lease, ans


def qualified_physical_envelope(base:PhysicalEnvelope, *, hint:UtilityHint|None=None, qualification=None,
                                context=None, plan=None, now=None, config=None, trust=TrustRegistry(), fixture=False):
    if context is None or plan is None or config is None or now is None:
        return _effective(base, ActuatorQualificationDecision(Status.UNQUALIFIED))
    evidence_decision = _resolve_context(context, qualification, trust, now, config.horizon, fixture)
    decision = _decision_for_plan(context, plan, now, config, base, qualification, evidence_decision,
                                  config.planning_budget_s, config.interval_s, 0.)
    return _effective(base, decision)


def apply_geometry_support(base_radius:float, support:GeometrySupport|None, *, expected_role='OBSTACLE_CENTER', frame_epoch=None, map_epoch=None, now=None):
    if support is None or not support.physical_attested: return base_radius
    if support.role!=expected_role or support.frame_epoch!=frame_epoch or support.map_epoch!=map_epoch: return base_radius
    if now is not None and support.expires_at<now: return base_radius
    return base_radius
