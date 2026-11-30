from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pytest

from workcell_r_v08.physics import PiecewiseTrajectory, nominal_robot, retreat_robot
from workcell_r_v12 import actuator_qualification as aq
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.contracts import EvidenceContext, PermitLease, Reject, UtilityHint
from workcell_r_v12.margin_attribution import retained_packets, shadow_state
from workcell_r_v12.state_bounds import build_state
from workcell_r_v08.runtime import Observation
from workcell_r_v12.supervisor import evaluate, permit_is_current, qualified_physical_envelope

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def fixture_module():
    from unittest.mock import patch
    with patch.object(sys, "path", [str(ROOT/"experiments"), *sys.path]):
        import actuator_qualification_fixture as fixture
        yield fixture


@pytest.fixture(scope="module")
def first(fixture_module):
    return fixture_module.measurements()["train"][0]


@pytest.mark.parametrize("change", [
    {"device_id":""}, {"units":("ms",)}, {"trajectory_clock":"other"}, {"quality":"bad"},
    {"receipt_s":-1.}, {"application_s":-1.}, {"calibration_id":""}, {"requested_command":"unknown"},
    {"voltage_v":float("inf")}, {"initial_position_m":float("nan")}, {"samples":()},
])
def test_invalid_measurements(first, change):
    with pytest.raises(ValueError):
        replace(first, **change).validate(.025)


def test_sample_resolution_and_stop_contract(first):
    first.validate(.025)
    samples = first.samples
    for bad in ((samples[0], samples[0], *samples[1:]), samples[::4], samples[:-1],
                (replace(samples[0], position_m=None, velocity_m_s=None), *samples[1:]),
                (samples[0], *samples[1:-1], replace(samples[-1], velocity_m_s=2.))):
        with pytest.raises(ValueError):
            replace(first, samples=bad).validate(.025)
    with pytest.raises(ValueError):
        replace(first.stop, stopped_at=first.stop.brake_onset_at)
    with pytest.raises(ValueError):
        replace(first, stop=replace(first.stop, final_speed_m_s=.01)).validate(.025)
    with pytest.raises(TypeError):
        aq.ActuatorMeasurement(stop=first.stop)


def test_disjoint_devices_sessions_and_commands(first):
    second = replace(first, stop=replace(first.stop, sample_id="second"))
    for splits in ({"train":[first, first]}, {"train":[first], "test":[second]},
                   {"train":[first], "test":[replace(second, device_id="another")]},
                   {"train":[first], "test":[replace(first, device_id="another",
                                          stop=replace(first.stop, session_id="another"))]}):
        with pytest.raises(ValueError):
            aq.validate_measurements(splits, max_gap_s=.025)


@pytest.fixture
def binding(fixture_module):
    fast, partial, expired, trust = fixture_module.mock_authority()
    active = aq.ActuatorCommandBinding("mock-plant", "runtime-session", "command-1")
    ev = fixture_module.mock_runtime_evidence(active, fast.digest)
    cfg = formal.config("nominal", False)
    plan = PiecewiseTrajectory.stationary(0., 5., [0.,0.,.9])
    obs = Observation("sensor", .15, .19, np.array([3.,0.,0.]))
    state = build_state([obs], .2, speed_bound=4., acceleration_bound=16.)
    base = fixture_module.ENVELOPE
    ctx = EvidenceContext(state,"map","synthetic-axis","sim-clock",5.,base.digest,
                          actuator_evidence=ev, active_actuator_command=active)
    return ctx, plan, cfg, base, fast, partial, expired, trust


def test_boundary_and_catalog_fallback(binding):
    ctx, plan, cfg, base, fast, partial, expired, trust = binding
    def run(att, context=ctx, fixture=True, registry=trust):
        # A stale caller-supplied fast-only config must also fall back to all four models.
        result = evaluate(context, plan, .2, replace(cfg, actuator_models=((.04,8.),)), base,
                          qualification=att, trust=registry, fixture=fixture)
        assert isinstance(result, PermitLease)
        return result.actuator_decision
    for att in (None, UtilityHint(.001, 100.), aq.StatisticalActuatorEstimate(.04,8.,.04,8.,"model"),
                expired, replace(fast, authorized=False), replace(fast, revocation_reason="withdrawn")):
        assert run(att).models == formal.CATALOG
    assert run(expired).status == aq.Status.EXPIRED
    assert run(fast, fixture=False).status == aq.Status.PROVENANCE_MISMATCH
    assert run(fast, registry=aq.TrustRegistry()).status == aq.Status.PROVENANCE_MISMATCH
    partial_ctx = replace(ctx, actuator_evidence=replace(ctx.actuator_evidence, attestation_digest=partial.digest))
    assert run(partial, partial_ctx).models == ((.06,6.),)
    assert run(partial).status == aq.Status.PROVENANCE_MISMATCH
    assert run(fast).models == ((.04,8.),)
    assert run(replace(fast, sample_count=0)).status == aq.Status.INSUFFICIENT_EVIDENCE
    assert run(fast, replace(ctx, actuator_evidence=replace(ctx.actuator_evidence, quality="BAD"))).status == aq.Status.INVALID_MEASUREMENT
    assert run(fast, replace(ctx, actuator_evidence=replace(ctx.actuator_evidence, condition=aq.OperatingCondition(9.,25.,0.,24.,1.)))).status == aq.Status.OUT_OF_SUPPORT
    effective = qualified_physical_envelope(base, context=partial_ctx, plan=plan, now=.2, config=cfg,
                                            qualification=partial, trust=trust, fixture=True)
    assert effective.actuator_models == ((.06,6.),) and effective.digest != base.digest


@pytest.mark.parametrize("change", [
    {"calibration_family": "different"}, {"software_version": "different"}, {"clock_id": "different"},
    {"frame_id": "different"}, {"attestation_digest": "unrelated"}, {"observation_id": " "},
])
def test_mismatched_runtime_evidence(binding, change):
    ctx, plan, cfg, base, fast, _, _, trust = binding
    evidence = ctx.actuator_evidence
    changed = replace(evidence, **change)
    lease = evaluate(replace(ctx, actuator_evidence=changed), plan, .2, cfg, base,
                     qualification=fast, trust=trust, fixture=True)
    assert lease.actuator_decision.status == aq.Status.PROVENANCE_MISMATCH
    assert lease.actuator_decision.models == formal.CATALOG


@pytest.mark.parametrize("field", ["device_id", "runtime_session_id", "command_id"])
def test_evidence_must_match_active_command(binding, field):
    ctx, plan, cfg, base, fast, _, _, trust = binding
    for active in (None, replace(ctx.active_actuator_command, **{field: "different"})):
        result = evaluate(replace(ctx, active_actuator_command=active), plan, .2, cfg, base,
                          qualification=fast, trust=trust, fixture=True)
        assert result.actuator_decision.status == aq.Status.PROVENANCE_MISMATCH
        assert result.actuator_decision.models == formal.CATALOG


def test_pinned_equipment_and_software_compatibility(binding):
    ctx, plan, cfg, base, fast, _, _, _ = binding
    assert ctx.active_actuator_command.runtime_session_id != fast.provenance.session_id
    def run(att, device, version, device_class):
        active = replace(ctx.active_actuator_command, device_id=device, device_class=device_class)
        ev = replace(ctx.actuator_evidence, binding=active, attestation_digest=att.digest, software_version=version)
        result = evaluate(replace(ctx, active_actuator_command=active, actuator_evidence=ev), plan, .2, cfg,
                          base, qualification=att, trust=aq.TrustRegistry(frozenset([att.digest])), fixture=True)
        return result.actuator_decision
    assert run(fast, "mock-plant", "mock-v1", None).status == aq.Status.QUALIFIED
    assert run(fast, "sibling", "mock-v1", "rig-class").status == aq.Status.PROVENANCE_MISMATCH
    att = replace(fast, provenance=replace(fast.provenance, device_class="rig-class",
                                           compatible_software_versions=("mock-v2",)))
    assert run(att, "sibling", "mock-v2", "rig-class").status == aq.Status.QUALIFIED
    for version, device_class in (("mock-v2", None), ("mock-v1", "other"), ("mock-v3", "rig-class")):
        assert run(att, "sibling", version, device_class).models == formal.CATALOG


def test_numpy_measurement_scalars_bind_to_the_same_runtime_snapshot(binding):
    ctx, plan, cfg, base, fast, _, _, trust = binding
    ev = ctx.actuator_evidence
    ev = replace(ev, captured_at=np.float32(0.), condition=replace(ev.condition, load_kg=np.int64(1)))
    ctx = replace(ctx, actuator_evidence=ev)
    lease = evaluate(ctx, plan, .2, cfg, base, qualification=fast, trust=trust, fixture=True)
    assert lease.actuator_decision.status == aq.Status.QUALIFIED
    restored = replace(ev, captured_at=0., condition=replace(ev.condition, load_kg=1))
    assert permit_is_current(lease, replace(ctx, actuator_evidence=restored), plan, .23,
                             qualification=fast, trust=trust, fixture=True)


@pytest.mark.parametrize("change", [
    {"captured_at": .1, "available_at": .09}, {"available_at": .21}, {"valid_from": .21},
    {"valid_until": 4.99}, {"captured_at": float("nan")}, {"valid_from": float("-inf")},
    {"valid_until": float("inf")},
])
def test_runtime_interval_must_cover_decision_and_backup(binding, change):
    ctx, plan, cfg, base, fast, _, _, trust = binding
    result = evaluate(replace(ctx, actuator_evidence=replace(ctx.actuator_evidence, **change)),
                      plan, .2, cfg, base, qualification=fast, trust=trust, fixture=True)
    assert result.actuator_decision.status == aq.Status.EXPIRED
    assert result.actuator_decision.models == formal.CATALOG


def test_lease_invalidation(binding):
    ctx, plan, cfg, base, fast, partial, _, trust = binding
    lease = evaluate(ctx, plan, .2, cfg, base, qualification=fast, trust=trust, fixture=True)
    assert (lease.actuator_decision.attestation_id, lease.actuator_decision.attestation_digest) == (fast.identity,fast.digest)
    assert not permit_is_current(lease, ctx, plan, .21, qualification=fast, trust=trust, fixture=True)
    assert permit_is_current(lease, ctx, plan, .23, qualification=fast, trust=trust, fixture=True)
    revoked = replace(trust, revoked_ids=frozenset((fast.identity,)))
    for att, store in ((partial, trust), (None,trust), (fast,revoked), (fast,aq.TrustRegistry())):
        assert not permit_is_current(lease, ctx, plan, .23, qualification=att, trust=store, fixture=True)
        result = evaluate(ctx, plan, .23, cfg, base, qualification=att, trust=store, fixture=True, expected_lease=lease)
        assert isinstance(result, Reject) and result.reason == "PERMIT_INVALIDATED"
    shortened = replace(ctx, actuator_evidence=replace(ctx.actuator_evidence, valid_until=.25))
    assert not permit_is_current(lease, shortened, plan, .23, qualification=fast, trust=trust, fixture=True)


def test_lease_binds_exact_snapshot_and_host_context(binding):
    ctx, plan, cfg, base, fast, _, expired, trust = binding
    ev = replace(ctx.actuator_evidence, valid_until=7.)
    ctx = replace(ctx, actuator_evidence=ev, evidence_expires_at=10.)
    lease = evaluate(ctx, plan, .2, cfg, base, qualification=fast, trust=trust, fixture=True)
    def current(context, candidate=plan, att=fast, registry=trust):
        return permit_is_current(lease, context, candidate, .23, qualification=att, trust=registry, fixture=True)
    assert current(replace(ctx, actuator_evidence=replace(ev)))
    assert lease.actuator_decision.runtime_evidence_digest == ev.digest
    assert not current(replace(ctx, actuator_evidence=replace(ev, attestation_digest=expired.digest)), att=expired)
    # Both authorizations remain pinned and would approve a fresh decision with the same bound.
    renewed = replace(fast, valid_until_s=6.)
    pins = replace(trust, approved_digests=trust.approved_digests | {renewed.digest})
    assert not current(replace(ctx, actuator_evidence=replace(ev, attestation_digest=renewed.digest)),
                       att=renewed, registry=pins)
    for field in ("session_id", "dataset_digest", "procedure_id", "calibration_id"):
        changed = replace(fast, provenance=replace(fast.provenance, **{field: aq.fingerprint("different")}))
        assert not current(replace(ctx, actuator_evidence=replace(ev, attestation_digest=changed.digest)), att=changed)
    for change in ({"observation_id": "second"}, {"available_at": .1},
                   {"captured_at": .01, "available_at": .01}, {"valid_from": .05}, {"valid_until": 6.},
                   {"quality": "bad"}, {"condition": replace(ev.condition, load_kg=1.2)},
                   {"condition": replace(ev.condition, load_kg=10.)}):
        assert not current(replace(ctx, actuator_evidence=replace(ev, **change)))
    for field in ("map_epoch", "clock_epoch", "frame_epoch"):
        assert not current(replace(ctx, **{field: "different"}))
    assert not current(replace(ctx, evidence_expires_at=9.))
    assert not current(ctx, PiecewiseTrajectory.stationary(0., 5., [0., 0., .89]))
    for field in ("runtime_session_id", "command_id"):
        active = replace(ev.binding, **{field: "different"})
        assert not current(replace(ctx, active_actuator_command=active))
        assert not current(replace(ctx, active_actuator_command=active, actuator_evidence=replace(ev, binding=active)))


def test_global_lease_with_runtime_context_requires_same_binding(binding):
    ctx, plan, cfg, base, fast, _, _, trust = binding
    ev = replace(ctx.actuator_evidence, condition=replace(ctx.actuator_evidence.condition, load_kg=9.))
    ctx = replace(ctx, actuator_evidence=ev)
    lease = evaluate(ctx, plan, .2, cfg, base, qualification=fast, trust=trust, fixture=True)
    assert isinstance(lease, PermitLease) and lease.actuator_decision.models == formal.CATALOG
    def current(context, att=fast, registry=trust):
        return permit_is_current(lease, context, plan, .23, qualification=att, trust=registry, fixture=True)
    assert current(ctx)
    assert not current(replace(ctx, active_actuator_command=replace(ev.binding, runtime_session_id="later")))
    assert not current(replace(ctx, actuator_evidence=replace(ev, observation_id="new")))
    assert not current(ctx, att=replace(fast, valid_until_s=.22))
    assert not current(ctx, registry=replace(trust, revoked_ids=frozenset([fast.identity])))


def test_continuous_enclosure_and_unsupported_shape(binding):
    ctx, _, cfg, base, fast, _, _, trust = binding
    plan = nominal_robot(.1,.35,5.,.9,8.,.8)
    now = .25
    command = now+2*cfg.planning_budget_s+cfg.interval_s
    decision = aq.resolve(fast,ctx.actuator_evidence,trust,now,5.,active_binding=ctx.active_actuator_command,
                          fixture=True)
    assert aq.covers_continuous_retreat(plan,now,cfg,decision)
    boundary, home = retreat_robot(plan, command+.04, 5., amax=8.)
    ts = np.linspace(now,home,401)
    threshold = cfg.obstacle_z_bound+cfg.radius+cfg.required_margin
    for d in (0.,.017,.04):
        for a in (8.,12.,64.):
            other, ends = retreat_robot(plan,command+d,5.,amax=a)
            assert ends <= home+1e-12
            assert np.all(other.position(ts)[:,2]+1e-12 >= np.minimum(threshold,boundary.position(ts)[:,2]))
    # An application window straddling a nominal acceleration change defaults to global.
    now = .045
    assert not aq.covers_continuous_retreat(plan,now,cfg,decision)
    obs = Observation("fresh", .01, .02, np.array([3.,0.,0.]))
    ctx = replace(ctx, state=build_state([obs], now, speed_bound=4., acceleration_bound=16.))
    lease = evaluate(ctx,plan,now,cfg,base,qualification=fast,trust=trust,fixture=True)
    assert lease.actuator_decision.models == formal.CATALOG


def test_frozen_monitor_integration(fixture_module):
    from capture_margin_rejections import known_parents, replay_parent
    frozen = ROOT/"baselines/v0.12_g2_extended"
    def hashes():
        return {p:hashlib.sha256(p.read_bytes()).digest() for p in frozen.rglob("*") if p.is_file()}
    before = hashes()
    key = ("joint_shift",179595405677849875)
    records = replay_parent((key, known_parents()[key]))
    verdicts = [fixture_module.diagnose_record(r)[2] for r in records]
    assert verdicts[0]["fast"][0] and all(not v["global"][0] for v in verdicts)
    assert hashes() == before


def test_full_frozen_fast_counts(fixture_module):
    replay = ROOT/"experiment_runs/margin-attribution/known-replay.jsonl"
    if not replay.exists():
        # Clean clones carry receipts and the portable single-parent integration above.
        receipt = json.loads((ROOT/"experiments/receipts/actuator-qualification-v1.json").read_text())
        results = receipt["diagnostic"]["first_monitor_pass"]
        assert [results[p]["fast"] for p in fixture_module.POLICIES] == [122,126]
        return
    fast, _, _, registry = fixture_module.mock_authority()
    counts = {p:0 for p in fixture_module.POLICIES}
    parents = set()
    reference = json.loads((ROOT/"experiments/receipts/g2-known-margin-attribution-v1.json").read_text())
    assert hashlib.sha256(replay.read_bytes()).hexdigest() == reference["replay_sha256"]
    for line in replay.read_text().splitlines():
        r = json.loads(line)
        e, = r["events"]
        cfg = formal.config(r["domain"],r["policy"]==fixture_module.POLICIES[1])
        st = shadow_state(retained_packets(e),e["at"],cfg,())
        active = aq.ActuatorCommandBinding("mock-plant", str(r["parent"]), r["policy"])
        ev = fixture_module.mock_runtime_evidence(active, fast.digest, observed_at=e["at"])
        ctx = EvidenceContext(st,"map","synthetic-axis","sim-clock",5.,fixture_module.ENVELOPE.digest,
                              actuator_evidence=ev, active_actuator_command=active)
        result = evaluate(ctx,PiecewiseTrajectory(**e["plan"]),e["at"],cfg,fixture_module.ENVELOPE,
                          qualification=fast,trust=registry,fixture=True)
        assert result.actuator_decision.status == aq.Status.QUALIFIED
        counts[r["policy"]] += isinstance(result,PermitLease)
        parents.add(r["parent"])
    assert len(parents)==400 and list(counts.values()) == [122,126]
