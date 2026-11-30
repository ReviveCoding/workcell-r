"""Complete reserved-time rollouts using independent synthetic actuator attestations."""
from collections import Counter
from dataclasses import replace
import hashlib
from pathlib import Path

import numpy as np
import pytest

from workcell_r_v12 import controller, feasibility_v12 as formal
from workcell_r_v12.actuator_episode import make_fixture_arm
from workcell_r_v12.actuator_qualification import fingerprint

BASELINE = Path(__file__).resolve().parents[3] / "baselines/v0.12_g2_extended"
INVALID = ("FAST_STATISTICAL_ONLY", "FAST_EXPIRED", "FAST_OUT_OF_SUPPORT", "FAST_PROVENANCE_MISMATCH")


def snapshot():
    return {p: hashlib.sha256(p.read_bytes()).digest()
            for p in BASELINE.rglob("*") if p.is_file()}


@pytest.fixture(scope="module", autouse=True)
def frozen_files():
    before = snapshot()
    assert before
    yield
    assert snapshot() == before


@pytest.fixture(scope="module")
def run():
    cache = {}
    def rollout(arm=None, expanded=False, domain="nominal", update=None, **actual):
        key = (arm, expanded, domain, update, tuple(actual.items()))
        if key not in cache:
            episode = formal.generate_episode(formal.seed(2 if domain == "out_of_bounds" else 0, 0),
                                              domain, with_labels=False)
            cfg = replace(formal.config(domain, expanded), **actual)
            adapter = make_fixture_arm(arm, runtime_update=update) if arm else None
            # Hold instrumentation time fixed so even derived timing fields compare exactly.
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(controller, "perf_counter", lambda: 0.)
                cache[key] = controller.evaluate_episode(episode, 0, cfg, "joint_schedule_retry",
                    start_override=float(episode.query_starts[0])+.02,
                    observations_override=formal.obs_global(episode), actuator_episode=adapter)
        return cache[key]
    return rollout


def equivalent(left, right):
    def behavior(result):
        trajectory = result["robot_trajectory"]
        fields = {k: v for k, v in result.items() if k not in ("robot_trajectory", "actuator_audit")}
        return fields, vars(trajectory)
    a, ta = behavior(left)
    b, tb = behavior(right)
    assert a == b
    assert ta.keys() == tb.keys()
    for field in ta:
        np.testing.assert_array_equal(ta[field], tb[field])


@pytest.mark.parametrize("expanded", [False, True], ids=["F0", "FEXP"])
def test_global_and_invalid_equivalence(run, expanded):
    reference = run("GLOBAL", expanded)
    legacy = run(None, expanded)
    assert "actuator_audit" not in legacy
    equivalent(reference, legacy)
    for arm in INVALID:
        result = run(arm, expanded)
        equivalent(result, reference)
        for event in result["actuator_audit"]["events"]:
            assert event["status"] == arm.removeprefix("FAST_")
            assert event["catalog_source"] == "global"
            assert event["models"] == formal.CATALOG


@pytest.mark.parametrize("arm,model", [("FAST_AUTH", (.04, 8.)), ("PARTIAL_AUTH", (.06, 6.))])
def test_qualified_events(run, arm, model):
    result = run(arm)
    audit = result["actuator_audit"]
    events = audit["events"]
    counts = Counter(e["stage"] for e in events)
    assert counts == audit["stage_counts"]
    assert len(events) == audit["decisions"]
    assert counts == {"start": 1, "permit": 3, "monitor": 3, "retreat": 1, "retry": 1, "retry_wait": 10}
    assert counts["monitor"] == result["monitor_checks"]
    assert counts["retreat"] == sum(r["stage"] == "monitor" and not r["allowed"] for r in events)
    assert counts["permit"] == sum(r["stage"] in ("start", "monitor", "retry_start") and r["allowed"] for r in events)
    commands = set()
    for i, e in enumerate(events):
        command = e["command"]["command_id"]
        evidence = e["evidence"]
        assert evidence["binding"] == e["command"]
        assert evidence["observation_id"] == command + "/observation"
        assert (evidence["frame_id"], evidence["clock_id"]) == (e["frame_epoch"], e["clock_epoch"])
        assert evidence["attestation_digest"] == fingerprint(audit["attestation"])
        if e["stage"] == "permit":
            guard = events[i - 1]
            assert guard["allowed"] and e["plan_hash"] == guard["plan_hash"]
            assert e["issued_for"] == command == guard["command"]["command_id"]
            assert e["issued_evidence_digest"] == fingerprint(guard["evidence"])
            assert e["at"] == guard["at"] + .02
            assert e["at"] < e["inspection_deadline"] < e["fallback_issue_deadline"]
        else:
            assert command not in commands
            commands.add(command)
        assert e["evidence"]["captured_at"] <= e["evidence"]["available_at"] <= e["at"]
        assert e["state_at"] <= e["at"]
        if e["captured_at"] is not None:
            assert e["captured_at"] <= e["available_at"] <= e["at"] + 1e-12
        assert e["status"] == "QUALIFIED"
        assert e["models"] == (model,)
        assert e["catalog_source"] == "authorized_boundary"


def test_runtime_update_invalidates_monitor_permit(run):
    def change(stage, now, context):
        if stage == "permit" and now > first_release:
            return replace(context, map_epoch="changed")
        return context
    first_release = next(e["at"] for e in run("FAST_AUTH")["actuator_audit"]["events"] if e["stage"] == "permit")
    result = run("FAST_AUTH", update=change)
    events = result["actuator_audit"]["events"]
    i = next(i for i, e in enumerate(events) if e["reason"] == "PERMIT_INVALIDATED")
    assert events[i]["stage"] == "permit" and not events[i]["allowed"]
    assert events[i]["issued_status"] == "QUALIFIED"
    assert events[i+1]["stage"] == "retreat"
    assert events[i+1]["models"] == formal.CATALOG
    assert events[i+1]["catalog_source"] == "global"


def test_ood_truth_is_audit_only(run):
    def until_retreat(result):
        rows = []
        for e in result["actuator_audit"]["events"]:
            rows.append((e["stage"], e["at"], e["plan_hash"], e["allowed"], e["reason"], e["models"]))
            if e["stage"] == "retreat":
                break
        return rows
    ood = run("FAST_AUTH", domain="out_of_bounds")
    covered = run("FAST_AUTH", domain="out_of_bounds", actual_control_delay_s=.04, actual_retreat_amax=8.)
    assert until_retreat(ood) == until_retreat(covered)
    assert any(e["allowed"] and "actuator_outside_catalog" in e["actual_breaches"]
               for e in ood["actuator_audit"]["events"] if e["stage"] == "permit")
    assert all(not e["actual_breaches"] for e in covered["actuator_audit"]["events"])


def test_uninflated_override_rejected():
    episode = formal.generate_episode(formal.seed(0, 0), "nominal", with_labels=False)
    with pytest.raises(ValueError, match="full sensor inflation"):
        controller.evaluate_episode(episode, 0, formal.config("nominal"), "joint_schedule_retry",
                                    observations_override=episode.observations_for_action(0),
                                    actuator_episode=make_fixture_arm("FAST_AUTH"))
