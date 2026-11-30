"""Exact vertical fixtures and full-supervisor regression tests for the radial abstraction."""
from dataclasses import replace

import numpy as np
import pytest

from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v08.runtime import Observation
from workcell_r_v12 import global_viability as gv
from workcell_r_v12.global_viability_episode import causal_snapshot, rollout, score


def static(z, start=0., end=.2):
    return PiecewiseTrajectory.stationary(start, end, [0., 0., z])


def packets(distance):
    return [Observation(f"fixture-{j}", t, t, [distance, 0., 0.], .1)
            for j, t in enumerate(np.arange(0., 5., .05))]


@pytest.mark.parametrize(("height", "expected"), [
    (.484, "blocked"), (.485, "unresolved"), (.488, "safe"), (.51, "safe"),
])
def test_exact_slab_distance(height, expected):
    stats = dict(cells=0, refined_cells=0)
    actual = gv.edge_status(static(height), gv.Support(0., 0., 4.), gv.Grid(), stats)
    assert actual == expected
    if actual == "safe":
        assert height - .08 >= .405
    assert bool(stats["refined_cells"]) == (height in (.485, .488))


def test_coarse_ambiguity_is_not_an_exclusion():
    support = gv.Support(0., 0., 4.)
    def status(factor):
        return gv.edge_status(static(.488), support, gv.Grid(refinement=factor),
                              dict(cells=0, refined_cells=0))
    assert status(1) == "unresolved"
    assert status(4) == "safe"


def test_interior_collision_with_safe_endpoints():
    path = PiecewiseTrajectory.from_accelerations([0., .2], [0, 0, .50], [0, 0, -.4], [[0, 0, 4.]])
    assert min(path.positions[:, 2]) > .485 and path.position(.1)[2] < .485
    assert gv.edge_status(path, gv.Support(0., 0., 4.), gv.Grid(), dict(cells=0, refined_cells=0)) != "safe"


def test_radial_acceleration_saturation_and_full_sensor_support():
    state = causal_snapshot(packets(2.)[:1], 0.)
    support = gv.Support.project(state)
    assert support.gap == pytest.approx(1.9)
    ramp = gv.Support(0., 3., 0.)
    np.testing.assert_allclose(ramp.radial([0., .125, .25, .5]), [3., 2.875, 2.5, 1.5])
    with pytest.raises(ValueError):
        causal_snapshot([packets(2.)[1]], 0.)
    with pytest.raises(ValueError):
        gv.Support.project(replace(state, speed_bound=2.5))


def test_crossing_cut_and_time_limit_even_with_free_staging():
    near = gv.Support(0., 0., 0.)
    cut = gv.crossing_cut(0., .2, near)
    assert cut["kind"] == "mandatory_return_crossing" and cut["distance_upper"] < .405
    assert gv.crossing_cut(4., .2, None)["kind"] == "deadline"
    assert gv.crossing_cut(0., .2, None)["kind"] == "invalid_evidence"
    assert gv.crossing_cut(0., .2, gv.Support(0., 30., 4.)) is None


def test_original_ball_witness_includes_accelerated_velocity_supports():
    state = causal_snapshot(packets(2.)[:5], .2)
    assert state.velocity_balls
    assert not gv.work_plane_witness(state, .21)["verified"]
    witness = gv.work_plane_witness(state, 1.2)
    assert witness["verified"] and witness["balls"] == len(state.packets) + len(state.velocity_balls)
    centers, radii = state.centers_radii(np.linspace(1.2, 5., 50))
    assert np.all(np.linalg.norm(centers, axis=-1) <= radii)


def test_far_work_dwell_return_requires_live_catalog_leases():
    record, robot, _ = rollout(packets(30.), 0., .3)
    truth = PiecewiseTrajectory.stationary(0., 5., [30., 0., 0.])
    score(record, robot, truth, (.04, 8.))
    assert record["classification"] == gv.VIABLE
    assert record["earliest_viable_commit"] == .02 and record["task_finished_at"] < 5.
    arrival = min(t for t, p in zip(robot.knots, robot.positions) if abs(p[2]) < 1e-8)
    np.testing.assert_allclose(robot.position([arrival, arrival+.3])[:, 2], 0., atol=1e-9)
    np.testing.assert_allclose(robot.state(5.)[:2], [[0., 0., gv.HOME], [0., 0., 0.]], atol=1e-9)
    leases = [g for t in record["trace"] for g in t["guards"] if g["allowed"]]
    assert len(leases) > 3
    assert all(len(g["backup_family"]) == 4 and g["next_inspection"] < g["evidence_expiry"]
               for g in leases)
    assert record["trace"][0]["catalog_search"][0]["branches"] >= 4
    assert record["packets"]["fixture-0@0.0"]["inflated_radius"] == pytest.approx(
        .1 + gv.ENVELOPE.sensor_support_inflation)


def test_arrival_gate_and_expired_evidence_abort():
    # An unarrived replacement cannot change the launch or preceding evidence.
    obs = packets(30.)
    first, robot, _ = rollout(obs[:1], 0., .2)
    second, _, _ = rollout([obs[0], replace(obs[1], available_at=4.9)], 0., .2)
    assert first["trace"] == second["trace"]
    assert first["outcome"] == "safe_abort"
    assert first["classification"] == gv.UNKNOWN
    score(first, robot, PiecewiseTrajectory.stationary(0., 5., [30., 0., 0.]), (.10, 4.))
    assert first["backup_path"]["home"] <= 5.
