"""Independent bounded-motion episodes for the Workcell-R v0.8 experiment.

Each episode has one continuous past/future obstacle path, an independent small
translation-only pose graph, and counterfactual sensor responses.  The graph is
a controlled WLS localization component, not an image-SLAM implementation.
Latent cases, onset times, true map error and future paths never enter features.
All stochastic support bounds used by runtime are analytic construction bounds;
realized errors are used only in diagnostics and outcome evaluation.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

try:
    from .physics import PiecewiseTrajectory, nominal_robot, continuous_clearance, motion_duration
    from .runtime import Observation
except ImportError:
    from physics import PiecewiseTrajectory, nominal_robot, continuous_clearance, motion_duration
    from runtime import Observation


ENVIRONMENT_CONFIG = {
    "version": "0.8.0-bounded-causal-episodes",
    "cases": ["stationary", "drift", "temporary_intrusion", "recovery"],
    "domains": ["nominal", "joint_shift", "out_of_bounds"],
    "path_beginning_s": -2.5, "path_horizon_s": 5.0, "motion_step_s": 0.05,
    "declared_obstacle_speed_bound": 2.5, "declared_obstacle_z_bound": 0.08,
    "nominal_motion_speed_limit": 2.0, "joint_motion_speed_limit": 2.5,
    "out_of_bounds_motion_speed_limit": 4.0,
    "nominal_acceleration_limit": 6.0, "joint_acceleration_limit": 8.0,
    "out_of_bounds_acceleration_limit": 16.0,
    "obstacle_z_range": [-0.06, 0.06], "radius": 0.4,
    "query_delays_s": [0.0, 0.08, 0.5], "fresh_captured_at_s": 0.4,
    "fresh_available_at_s": 0.5,
    "cache_age_range_s": [0.2, 1.6], "cache_gaps_s": [0.2, 0.2],
    "dispatch_range_s": [0.03, 0.25], "dwell_range_s": [0.2, 1.0],
    "nominal_command_speed": 0.8, "backup_speed_capability": 1.6,
    "stream_capture_period_s": 0.05,
    "nominal_stream_latency_range_s": [0.04, 0.08],
    "joint_stream_latency_range_s": [0.06, 0.12],
    "map_nodes": 9, "odom_coordinate_error_bound": 0.012,
    "loop_coordinate_error_bound": 0.015,
    "sensor_coordinate_noise_bound": 0.025, "cue_coordinate_noise_bound": 0.01,
    "out_of_bounds_noise_multiplier": 2.0,
    "scope": "synthetic 3D point observations; independent translation WLS maps; no real phone/robot claim",
}


# Anchored translation-only graph: eight consecutive odometry edges and one
# final loop edge from node 0 to node 8. The same projection solves every graph,
# while every parent's measurements and its entire error draw are independent.
_A = np.eye(8)
_A[np.arange(1, 8), np.arange(7)] = -1.0
_A = np.vstack((_A, np.eye(8)[-1]))
_MEASUREMENT_BOUNDS = np.r_[np.full(8, .012), .015]
_WEIGHTS = 1.0 / _MEASUREMENT_BOUNDS**2
_NORMAL = _A.T @ (_WEIGHTS[:, None] * _A)
_PROJECTION = np.linalg.solve(_NORMAL, _A.T * _WEIGHTS)
_NEW_COORDINATE_BOUNDS = np.r_[0., np.abs(_PROJECTION) @ _MEASUREMENT_BOUNDS]
_OLD_COORDINATE_BOUNDS = np.arange(9) * .012


FEATURE_NAMES = (
    [f"raw_{j}_{axis}" for j in range(3) for axis in "xyz"]
    + [f"cue_{j}_{axis}" for j in range(3) for axis in "xyz"]
    + [f"quality_{j}" for j in range(3)]
    + [f"view_{j}" for j in range(3)]
    + ["latest_gap", "older_gap", "age_at_actual_start", "dwell", "map_revision_norm"]
    + ["query_reuse", "query_reinterpret", "query_fresh", "latest_error_radius"]
    + [f"corrected_{j}_{axis}" for j in range(3) for axis in "xyz"]
    + [f"observed_velocity_{axis}" for axis in "xyz"]
    + [f"raw_worksite_clearance_{j}" for j in range(3)]
    + [f"corrected_worksite_clearance_{j}" for j in range(3)]
    + ["linear_start_clearance", "linear_task_end_clearance", "actual_start_time", "latest_capture_time"]
)


@dataclass(frozen=True)
class Episode:
    seed: int
    domain: str
    case: int
    obstacle: PiecewiseTrajectory
    observations: tuple[Observation, ...]
    fresh_observation: Observation
    query_histories: tuple[tuple[Observation, ...], ...]
    pre_features: np.ndarray
    post_features: np.ndarray
    query_starts: np.ndarray
    dwell: float
    nominal_failure: np.ndarray | None
    nominal_minimum: np.ndarray | None
    nominal_hit_time: np.ndarray | None
    nominal_censor_time: np.ndarray
    map_diagnostics: dict
    sensor_diagnostics: dict
    motion_diagnostics: dict

    def observations_for_action(self, action: int) -> tuple[Observation, ...]:
        """Only responses actually acquired by this query plus the common stream.

        Reuse cannot consume the unrequested reinterpreted cache. Fresh cannot
        arrive before 0.5 s. Runtime still filters every packet by available_at.
        """
        if action not in (0, 1, 2):
            raise ValueError("Query action must be 0,1,2")
        stream = tuple(o for o in self.observations if "-stream-" in o.capture_id)
        cache = self.query_histories[0] if action == 0 else self.query_histories[1]
        packets = stream + cache + ((self.fresh_observation,) if action == 2 else ())
        return tuple(sorted(packets, key=lambda o: (o.available_at, o.captured_at, o.capture_id)))


def _obstacle(rng, domain):
    case = int(rng.integers(0, 4))
    shifted = domain != "nominal"
    stress = domain == "out_of_bounds"
    speed_limit = 4.0 if stress else (2.5 if shifted else 2.0)
    acceleration_limit = 16.0 if stress else (8.0 if shifted else 6.0)
    angle = rng.uniform(-np.pi, np.pi)
    unit = np.array([np.cos(angle), np.sin(angle), 0.0])
    z = float(rng.uniform(-.06, .06))
    ranges = [(0.75, 2.4), (0.8, 2.5), (1.0, 2.5), (0.15, 0.5)]
    radius = float(rng.uniform(*ranges[case]))
    knots = np.linspace(-2.5, 5.0, 151)
    if case == 0:
        radial_speed = 0.0
    elif case == 1:
        radial_speed = -float(rng.uniform(.15, .85)) * (2.8 if stress else (1.4 if shifted else 1.0))
    elif case == 3:
        radial_speed = float(rng.uniform(.25, .70)) * (2.8 if stress else (1.4 if shifted else 1.0))
    else:
        radial_speed = 0.0
    radial_speed = float(np.clip(radial_speed, -speed_limit, speed_limit))
    onset = float(rng.uniform(-.3, 2.2))
    intrusion_duration = float(rng.uniform(.8, 1.5))
    p = np.empty((len(knots), 3)); v = np.empty_like(p)
    a = np.zeros((len(knots)-1, 3))
    initial_radial = radius + radial_speed * knots[0]
    p[0] = unit * initial_radial + [0., 0., z]
    v[0] = unit * radial_speed
    for j, dt in enumerate(np.diff(knots)):
        if case == 2:
            # One trajectory defines observations before, during and after onset.
            # The controller's target changes only at the specified scene event.
            active = knots[j] >= onset and knots[j] < onset + intrusion_duration
            target = 0.0 if active else radius
            radial = float(np.dot(p[j], unit))
            old_speed = float(np.dot(v[j], unit))
            desired = float(np.clip(4.0*(target-radial), -speed_limit, speed_limit))
            requested_acceleration = np.clip((desired-old_speed)/dt, -acceleration_limit, acceleration_limit)
            new_speed = float(np.clip(old_speed+requested_acceleration*dt, -speed_limit, speed_limit))
            a[j] = unit * ((new_speed-old_speed)/dt)
        p[j+1] = p[j] + v[j]*dt + .5*a[j]*dt*dt
        v[j+1] = v[j] + a[j]*dt
    path = PiecewiseTrajectory(knots, p, v, a)
    actual_max_speed = float(np.linalg.norm(v, axis=1).max())
    actual_max_acc = float(np.linalg.norm(a, axis=1).max())
    dt = np.diff(knots)[:, None]
    p_residual = float(np.max(np.abs(p[1:] - p[:-1] - v[:-1]*dt - .5*a*dt*dt)))
    v_residual = float(np.max(np.abs(v[1:] - v[:-1] - a*dt)))
    return case, path, unit, {
        "maximum_true_speed": actual_max_speed,
        "maximum_true_acceleration": actual_max_acc,
        "maximum_absolute_z": float(np.max(np.abs(p[:, 2]))),
        "position_continuity_residual": p_residual,
        "velocity_continuity_residual": v_residual,
        "declared_speed_bound_violated": actual_max_speed > 2.5 + 1e-10,
        "declared_slab_bound_violated": float(np.max(np.abs(p[:, 2]))) > .08,
        "generator_speed_limit": speed_limit, "generator_acceleration_limit": acceleration_limit,
        "onset_ground_truth_only": onset if case == 2 else None,
        "return_event_ground_truth_only": onset+intrusion_duration if case == 2 else None,
        "nominal_radius_parameter": radius,
        "note": "Radius parameter is r(0) for constant-velocity cases; pre-zero intrusion may already change r(0).",
    }


def _pose_graph(rng):
    truth = np.column_stack((np.linspace(0., .8, 9), .15*np.sin(np.linspace(0., np.pi, 9)),
                             .05*np.sin(np.linspace(0., 2*np.pi, 9))))
    true_measurements = np.vstack((np.diff(truth, axis=0), truth[-1]))
    noise = rng.uniform(-1., 1., (9, 3)) * _MEASUREMENT_BOUNDS[:, None]
    measured = true_measurements + noise
    old = np.vstack((np.zeros(3), np.cumsum(measured[:8], axis=0)))
    revised = np.vstack((np.zeros(3), _PROJECTION @ measured))
    residual = float(np.max(np.abs(_A.T @ (_WEIGHTS[:, None] * (_A @ revised[1:] - measured)))))
    old_error, new_error = old-truth, revised-truth
    return old_error, new_error, {
        "scope": "independent anchored 9-node translation-only WLS graph; one final loop edge",
        "truth_poses": truth.tolist(), "old_estimated_poses": old.tolist(),
        "revised_estimated_poses": revised.tolist(),
        "old_position_rmse": float(np.sqrt(np.mean(np.sum(old_error**2, axis=1)))),
        "revised_position_rmse": float(np.sqrt(np.mean(np.sum(new_error**2, axis=1)))),
        "normal_equation_residual": residual,
        "old_coordinate_support_bounds": _OLD_COORDINATE_BOUNDS.tolist(),
        "revised_coordinate_support_bounds": _NEW_COORDINATE_BOUNDS.tolist(),
        "bound_derivation": "absolute WLS measurement influence times coordinate noise support; Euclidean radius is sqrt(3) times coordinate bound",
        "old_bound_violations": int(np.sum(np.linalg.norm(old_error, axis=1) > np.sqrt(3)*_OLD_COORDINATE_BOUNDS+1e-12)),
        "revised_bound_violations": int(np.sum(np.linalg.norm(new_error, axis=1) > np.sqrt(3)*_NEW_COORDINATE_BOUNDS+1e-12)),
    }


def _measurement(rng, true_position, unit, map_error, map_coordinate_bound, domain):
    quality = float(rng.uniform(.35, 1.))
    view = float(rng.uniform(0., 1.) + (.8 if domain != "nominal" else 0.))
    bias = .025 + .04*view*view + .03*(1-quality)
    multiplier = 2.0 if domain == "out_of_bounds" else 1.0
    error_noise = rng.uniform(-.025, .025, 3)*multiplier
    cue_noise = rng.uniform(-.01, .01, 3)*multiplier
    raw = true_position + map_error + unit*bias + error_noise
    cue = -.75*unit*bias + cue_noise
    corrected = raw + cue
    # Declared bounds intentionally remain unchanged in the stress domain.
    radius = math.sqrt(3)*map_coordinate_bound + .25*bias + math.sqrt(3)*(.025+.01)
    actual_error = float(np.linalg.norm(corrected-true_position))
    return {"raw": raw, "cue": cue, "corrected": corrected,
            "quality": quality, "view": view, "error_radius": radius,
            "actual_error_for_audit": actual_error,
            "bound_miss_for_audit": actual_error > radius+1e-12}


def _obs(capture_id, captured_at, available_at, measurement):
    return Observation(capture_id, float(captured_at), float(available_at), measurement["corrected"],
                       float(measurement["error_radius"]), float(measurement["quality"]))


def _features(history, times, start, dwell, revision_norm, action):
    raw = np.stack([m["raw"] for m in history])
    cue = np.stack([m["cue"] for m in history])
    corrected = raw+cue
    gap = times[0]-times[1]
    age = start-times[0]
    velocity = (corrected[0]-corrected[1])/gap
    first = corrected[0] + velocity*age
    last = first + velocity*(2*motion_duration(vmax=ENVIRONMENT_CONFIG["nominal_command_speed"])+dwell)
    features = np.r_[raw.ravel(), cue.ravel(), [m["quality"] for m in history],
                     [m["view"] for m in history],
                     gap, times[1]-times[2], age, dwell, revision_norm,
                     np.eye(3)[action], history[0]["error_radius"], corrected.ravel(), velocity,
                     np.linalg.norm(raw, axis=1)-.4, np.linalg.norm(corrected, axis=1)-.4,
                     np.linalg.norm(first)-.4, np.linalg.norm(last)-.4, start, times[0]]
    if features.shape != (len(FEATURE_NAMES),) or not np.isfinite(features).all():
        raise AssertionError("Observed feature schema mismatch")
    features.setflags(write=False)
    return features


def nominal_labels(obstacle, query_starts, dwell, horizon=5.):
    failed, minimum, hit = [], [], []
    for start in query_starts:
        robot = nominal_robot(float(start), float(dwell), horizon=horizon,
                              vmax=ENVIRONMENT_CONFIG["nominal_command_speed"])
        result = continuous_clearance(obstacle, robot, 0., horizon, radius=.4)
        if result["first_violation"] is not None and result["first_violation"] < start-1e-10:
            raise ValueError("A pre-start home failure cannot be labeled as a future task event")
        failed.append(result["failed"])
        minimum.append(result["minimum_margin"])
        hit.append(np.inf if result["first_violation"] is None else result["first_violation"]-start)
    return np.asarray(failed, bool), np.asarray(minimum), np.asarray(hit)


def generate_episode(seed: int, domain: str = "nominal", *,
                     with_labels: bool = True, with_observations: bool = True) -> Episode:
    if domain not in ENVIRONMENT_CONFIG["domains"]:
        raise ValueError(f"Unknown domain: {domain}")
    seeds = np.random.SeedSequence(int(seed)).spawn(4)
    path_rng, map_rng, query_rng, stream_rng = [np.random.default_rng(s) for s in seeds]
    case, obstacle, unit, motion_diag = _obstacle(path_rng, domain)
    old_error, revised_error, map_diag = _pose_graph(map_rng)
    age = float(query_rng.uniform(.2, 1.6))
    times = np.array([-age, -age-.2, -age-.4])
    # This is a declared simulated event schedule, not a measured solver or
    # transport latency. All pose-graph measurements arrive before the revised
    # map result at decision time zero. Reprojecting old object captures takes
    # a separate 0.08 s; it never changes their original capture timestamps.
    node_times = np.interp(np.arange(9), [0, 3, 4, 5, 8],
                           [-age-1.0, times[2], times[1], times[0], -.05])
    odom_available = node_times[1:] + .01
    closure_available = -.04
    revision_available = 0.0
    assert np.all(np.diff(node_times) > 0)
    assert np.array_equal(node_times[[5, 4, 3]], times)
    assert np.all(odom_available <= revision_available)
    assert closure_available <= revision_available
    map_diag.update({
        "node_observed_at": node_times.tolist(),
        "odom_edge_available_at": odom_available.tolist(),
        "final_closure_available_at": closure_available,
        "revised_map_result_available_at": revision_available,
        "cache_reprojection_available_at": .08,
        "all_map_inputs_available_before_revision": True,
        "cache_node_alignment": True,
        "timestamp_scope": "declared simulated event schedule; not measured SLAM, solver, sensor, or transport latency",
    })
    dispatch = float(query_rng.uniform(.03, .25))
    starts = np.array([0., .08, .5]) + dispatch
    dwell = float(query_rng.uniform(.2, 1.))
    raw_history, revised_history = [], []
    cache_observations, revised_observations = [], []
    sensor_audit = []
    for j, node in enumerate((5, 4, 3)):
        truth = obstacle.position(times[j])
        raw = _measurement(query_rng, truth, unit, old_error[node], _OLD_COORDINATE_BOUNDS[node], domain)
        revised = dict(raw)
        revised["raw"] = raw["raw"] + revised_error[node]-old_error[node]
        revised["corrected"] = revised["raw"]+raw["cue"]
        revised["error_radius"] = raw["error_radius"] + math.sqrt(3)*(_NEW_COORDINATE_BOUNDS[node]-_OLD_COORDINATE_BOUNDS[node])
        revised["actual_error_for_audit"] = float(np.linalg.norm(revised["corrected"]-truth))
        revised["bound_miss_for_audit"] = revised["actual_error_for_audit"] > revised["error_radius"]+1e-12
        capture_id = f"episode-{seed}-cache-{j}"
        cache_observations.append(_obs(capture_id, times[j], times[j]+.02, raw))
        revised_observations.append(_obs(capture_id, times[j], .08, revised))
        raw_history.append(raw); revised_history.append(revised)
        sensor_audit.extend((raw, revised))
    fresh = _measurement(query_rng, obstacle.position(.4), unit, revised_error[8],
                         _NEW_COORDINATE_BOUNDS[8], domain)
    fresh_observation = _obs(f"episode-{seed}-query-fresh", .4, .5, fresh)
    sensor_audit.append(fresh)
    histories = (raw_history, revised_history, [fresh, revised_history[0], revised_history[1]])
    capture_times = (times, times, np.array([.4, times[0], times[1]]))
    revision_norm = float(np.linalg.norm(revised_error[5]-old_error[5]))
    post = np.stack([_features(histories[a], capture_times[a], starts[a], dwell, revision_norm, a)
                     for a in range(3)])
    post.setflags(write=False)
    pre = post[0].copy(); pre.setflags(write=False)
    # Passive stream packets are potential observations; only arrivals selected
    # by runtime count as used. The independent fresh-query response is excluded
    # from this common bank and is supplied separately to the requesting policy.
    observations = cache_observations + revised_observations
    stream_bound_misses = 0
    if with_observations:
        lower, upper = (.04, .08) if domain == "nominal" else (.06, .12)
        for j, capture in enumerate(np.linspace(0., 5., 101)):
            measured = _measurement(stream_rng, obstacle.position(capture), unit, revised_error[8],
                                    _NEW_COORDINATE_BOUNDS[8], domain)
            delay = float(stream_rng.uniform(lower, upper))
            observations.append(_obs(f"episode-{seed}-stream-{j}", capture, capture+delay, measured))
            sensor_audit.append(measured)
            stream_bound_misses += int(measured["bound_miss_for_audit"])
    observation_tuple = tuple(sorted(observations, key=lambda o: (o.available_at, o.captured_at, o.capture_id)))
    query_histories = (tuple(cache_observations), tuple(revised_observations),
                       (fresh_observation, revised_observations[0], revised_observations[1]))
    failed, minimum, hit = nominal_labels(obstacle, starts, dwell) if with_labels else (None, None, None)
    sensor_diag = {
        "audited_interpretations": len(sensor_audit),
        "physical_capture_count": 4 + (101 if with_observations else 0),
        "bound_miss_count": sum(int(m["bound_miss_for_audit"]) for m in sensor_audit),
        "stream_bound_miss_count": stream_bound_misses,
        "maximum_actual_error": max(m["actual_error_for_audit"] for m in sensor_audit),
        "maximum_declared_error_radius": max(m["error_radius"] for m in sensor_audit),
        "cache_capture_times": times.tolist(), "fresh_captured_at": .4, "fresh_available_at": .5,
        "dispatch": dispatch,
        "note": "3 cache captures have old/revised interpretations; one fresh response; stream is separate. Realized errors are evaluator-only.",
    }
    return Episode(int(seed), domain, case, obstacle, observation_tuple, fresh_observation, query_histories,
                   pre, post, starts, dwell, failed, minimum, hit, 5.0-starts,
                   map_diag, sensor_diag, motion_diag)


def observations_for_query(episode: Episode, action: int):
    """Compatibility spelling of the query-specific causal observation bank."""
    return episode.observations_for_action(action)
