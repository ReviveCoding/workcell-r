"""Physical continuity and causal authorization tests for brake/hold/resume."""
from dataclasses import replace
import numpy as np
import pytest

from workcell_r_v08.physics import PiecewiseTrajectory, nominal_robot, retreat_robot
from workcell_r_v08.runtime import Observation
from workcell_r_v12.continuation_control import complete_plan, run_controller
from workcell_r_v12.global_viability import CFG, ENVELOPE, HOME
from workcell_r_v12.global_viability_episode import score


def dwell_duration(plan):
    longest = current = 0.0
    for i, dt in enumerate(np.diff(plan.knots)):
        at_rest = (abs(plan.positions[i, 2]) < 1e-8
                   and abs(plan.velocities[i, 2]) < 1e-8
                   and abs(plan.accelerations[i, 2]) < 1e-8)
        current = current+float(dt) if at_rest else 0.0
        longest = max(longest, current)
    return longest


def packets(distance=20.0):
    return [Observation(f"fixture-{j}", float(t), float(t),
                        [distance, 0, 0], 0.10)
            for j, t in enumerate(np.arange(0, 5.01, 0.05))]


@pytest.mark.parametrize("release", [0.15, 0.22, 0.30, 0.42])
@pytest.mark.parametrize("profile", [(0.4, 1.6), (0.8, 1.2), (1.6, 1.6)])
def test_replan_preserves_prefix_and_full_task(release, profile):
    original = nominal_robot(0.1, 0.3, vmax=1.6)
    changed, details = complete_plan(original, release, 0.3, profile)
    times = np.linspace(0, release, 31)
    assert np.max(np.abs(changed.position(times)-original.position(times))) < 1e-10
    assert np.max(np.abs(changed.state(times)[1]-original.state(times)[1])) < 1e-10
    assert dwell_duration(changed) >= 0.3-1e-9
    assert np.min(changed.positions[:, 2]) >= -1e-8
    assert np.max(np.abs(changed.velocities[:, 2])) <= 1.6+1e-8
    assert np.max(np.abs(changed.accelerations[:, 2])) <= 8+1e-8
    assert details["finish"] <= 5
    assert np.linalg.norm(changed.position(5)-[0, 0, HOME]) < 1e-8
    assert np.linalg.norm(changed.state(5)[1]) < 1e-8


def test_brake_hold_is_a_physical_prefix():
    original = nominal_robot(0.1, 0.3, vmax=1.6)
    changed, details = complete_plan(original, 0.35, 0.3, (1.6, 1.6), brake_hold=True)
    times = np.linspace(0, 0.35, 30)
    assert np.max(np.abs(changed.position(times)-original.position(times))) < 1e-10
    stop = details["brake_end"]
    assert abs(changed.state(stop)[1][2]) < 1e-8
    assert np.max(np.abs(changed.position([stop, stop+0.35])[:, 2]-changed.position(stop)[2])) < 1e-8
    assert dwell_duration(changed) >= 0.3-1e-8


def test_deadline_is_not_extended():
    original = PiecewiseTrajectory.stationary(0, 5, [0, 0, 0.53])
    with pytest.raises(ValueError, match="deadline"):
        complete_plan(original, 4.0, 0.8, (1.6, 1.6))


def test_missing_evidence_defers():
    record, plan = run_controller([], 0.1, 0.3)
    assert record["outcome"] == "deferred"
    assert not record["started"]
    assert np.linalg.norm(plan.position(5)-[0, 0, HOME]) < 1e-10


def test_far_scene_completes_without_relaxing_catalog():
    record, plan = run_controller(packets(), 0.1, 0.3)
    assert record["outcome"] == "completed"
    assert record["task_finished_at"] <= 5
    assert dwell_duration(plan) >= 0.3-1e-8
    for t in record["trace"]:
        assert t["available"] is None or t["available"] <= t["t"]+1e-10
        if t["permitted"]:
            assert t["models"] == 4
            assert {(m["delay"], m["amax"]) for m in t["guard_models"]} == set(ENVELOPE.actuator_models)
    obstacle = PiecewiseTrajectory.stationary(0, 5, [20, 0, 0])
    score(record, plan, obstacle, (0.1, 4.0))
    assert record["outcome"] == "completed"


def test_newest_invalid_packet_forces_preproved_fallback():
    stream = [o for o in packets() if o.captured_at < 1.0]
    stream.append(Observation("invalid-new", 1.0, 1.0, [20, 0, 0], 0.1, valid=False))
    record, plan = run_controller(stream, 0.1, 0.3)
    assert record["outcome"] == "safe_abort"
    assert record["fallback_command"] is not None
    permitted = [t for t in record["trace"] if t["permitted"]]
    assert abs(record["fallback_command"]-permitted[-1]["deadline"]) < 1e-10
    denied = record["trace"][-1]
    assert not denied["permitted"]
    assert denied["reason"] == "latest_invalid" or denied["release_reason"] == "latest_invalid"
    for delay, amax in ENVELOPE.actuator_models:
        backup, home = retreat_robot(plan, record["fallback_command"]+delay,
                                     horizon=5, home_z=HOME, amax=amax, vmax=1.6)
        assert home <= 5
        assert np.linalg.norm(backup.position(5)-[0, 0, HOME]) < 1e-8
