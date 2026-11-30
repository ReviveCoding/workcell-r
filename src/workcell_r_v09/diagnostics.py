"""Causal query controls and isolated physical-factor experiments for v0.9.

All old modules are imported read-only. No evaluator truth is passed to the
runtime guard. Truth is used for generating observations and scoring only.
Diagnostic timings below measure host work; the v0.8 compatibility controller
retains its declared simulation clock. The new v0.9 controller owns causal
compute-delay experiments. No timing measured here is a phone/robot benchmark.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import math
import time

import numpy as np

from workcell_r_v08 import environment as env
from workcell_r_v08.physics import (PiecewiseTrajectory, nominal_robot, retreat_robot,
                                    continuous_clearance, motion_duration)
from workcell_r_v08.runtime import (Observation, RuntimeConfig, PolicySpec,
                                   latest_observation, guard_bound)


STAGE_IDS = {"development": 1, "training": 2, "calibration": 3,
             "certification": 4, "test_nominal": 5, "test_joint_shift": 6,
             "stress": 7, "diagnostic": 8}
FACTORS = ("baseline", "speed_only", "acceleration_only", "motion_only",
           "sensor_only", "latency_only", "all_environment")


def independent_episode_seeds(study_seed, stage, count):
    """Disjoint integer namespaces for registered stages, count < 1,000,000.

    This prevents ID reuse. Independence also requires independent generation
    streams and an appropriate population design; unique IDs do not prove it.
    """
    if stage not in STAGE_IDS or not isinstance(study_seed, (int, np.integer)) or study_seed < 0:
        raise ValueError("Unknown stage or invalid study seed")
    if int(count) != count or not 0 <= count < 1_000_000:
        raise ValueError("Each stage supports fewer than one million parents")
    base = int(study_seed)*1_000_000_000 + STAGE_IDS[stage]*1_000_000
    if base+count >= np.iinfo(np.int64).max:
        raise ValueError("Study namespace exceeds signed 64-bit IDs")
    return np.arange(base, base+count, dtype=np.int64)


def _trajectory_hash(path):
    h = hashlib.sha256()
    for a in (path.knots, path.positions, path.velocities, path.accelerations):
        h.update(np.asarray(a, dtype="<f8").tobytes())
    return h.hexdigest()


def observation_hash(observations):
    h = hashlib.sha256()
    for o in sorted(observations, key=lambda o: (o.available_at, o.captured_at, o.capture_id)):
        h.update(o.capture_id.encode())
        h.update(np.r_[o.captured_at, o.available_at, o.error_radius, o.quality,
                       float(o.valid), o.position].astype("<f8").tobytes())
    return h.hexdigest()


def runtime_config(domain="nominal", **overrides):
    c = RuntimeConfig(nominal_vmax=.8,
                      actual_control_delay_s=.10 if domain == "out_of_bounds" else .04,
                      actual_retreat_amax=4. if domain == "out_of_bounds" else 8.)
    return replace(c, **overrides)


def evaluate_fixed_plan(obstacle, observations, start, dwell, *, name="fixed_reuse",
                        config=None, allow_start=True, nominal_plan_amax=8.,
                        interval_s=.1, monitor=True, start_guard=True):
    """v0.8-compatible controller with declared backup and nominal plan separated.

    RuntimeConfig.amax is the DECLARED retreat capability. The nominal approach
    remains fixed at nominal_plan_amax=8 in repaired-declaration experiments.
    Thus changing the declared brake bound does not silently change the nominal
    robot path. The actual retreat uses actual_retreat_amax. We record the
    whole fixed-horizon path using the independent continuous evaluator.
    """
    if config is None:
        config = runtime_config()
    if not 0 < interval_s <= config.max_interval_s or nominal_plan_amax <= 0:
        raise ValueError("Invalid monitor interval or nominal acceleration")
    t0 = time.perf_counter_ns()
    obs_bank = tuple(sorted(observations, key=lambda o: (o.available_at, o.captured_at, o.capture_id)))
    nominal_speed = config.vmax if config.nominal_vmax is None else config.nominal_vmax
    nominal = nominal_robot(start, dwell, config.horizon, config.home_z,
                            nominal_plan_amax, nominal_speed)
    task_end = start+2*motion_duration(config.home_z, nominal_plan_amax, nominal_speed)+dwell
    plant_delay = config.control_delay_s if config.actual_control_delay_s is None else config.actual_control_delay_s
    plant_amax = config.amax if config.actual_retreat_amax is None else config.actual_retreat_amax
    interval = float(np.clip(interval_s, config.min_interval_s, config.max_interval_s))
    trace, used, guard_ns = [], set(), []
    robot = nominal
    started, aborted = bool(allow_start), False
    abort_at = applied_at = home_at = first_warning = trigger = None

    def inspect(now):
        observation = latest_observation(obs_bank, now)
        tick = time.perf_counter_ns()
        answer = guard_bound(nominal, now, interval, observation, config)
        guard_ns.append(time.perf_counter_ns()-tick)
        if observation is not None:
            used.add(observation.capture_id)
        trace.append({"at": float(now), "next_interval": interval,
                      "capture_id": None if observation is None else observation.capture_id,
                      "captured_at": None if observation is None else observation.captured_at,
                      "available_at": None if observation is None else observation.available_at,
                      **answer})
        return answer

    if started and start_guard:
        result = inspect(float(start))
        if not result["allowed"]:
            started = False
            first_warning, trigger = float(start), result["reason"]
    monitor_checks = 0
    if started and monitor:
        now = float(start+interval if start_guard else start)
        while now < task_end-1e-10:
            answer = inspect(now)
            monitor_checks += 1
            if not answer["allowed"]:
                aborted = True
                abort_at = first_warning = float(now)
                applied_at = min(config.horizon, now+plant_delay)
                trigger = answer["reason"]
                robot, home_at = retreat_robot(nominal, applied_at, config.horizon,
                                              config.home_z, plant_amax, config.vmax)
                break
            now += interval
    if not started:
        robot = PiecewiseTrajectory.stationary(0., config.horizon, [0., 0., config.home_z])
    score = continuous_clearance(robot, obstacle, 0., config.horizon, config.radius)
    nominal_score = score if robot is nominal else continuous_clearance(nominal, obstacle, 0., config.horizon, config.radius)
    outcome = "failed" if score["failed"] else ("deferred" if not started else ("safe_abort" if aborted else "completed"))
    return {"policy": name, "outcome": outcome, "started": started,
            "aborted": aborted, "abort_at": abort_at, "applied_at": applied_at,
            "returned_home_at": home_at, "first_warning": first_warning,
            "task_end": float(task_end), "guard_checks": len(trace),
            "monitor_checks": monitor_checks, "observations_used": len(used),
            "distinct_used_capture_ids": sorted(used), "trigger_reason": trigger,
            "declared_control_delay_s": config.control_delay_s,
            "actual_control_delay_s": plant_delay,
            "declared_retreat_amax": config.amax, "actual_retreat_amax": plant_amax,
            "nominal_plan_amax": float(nominal_plan_amax),
            "planned_speed": nominal_speed, "backup_speed": config.vmax,
            "nominal_failed": nominal_score["failed"],
            "nominal_first_violation": nominal_score["first_violation"],
            "host_evaluation_seconds": (time.perf_counter_ns()-t0)/1e9,
            "host_guard_seconds": sum(guard_ns)/1e9,
            "host_guard_max_seconds": max(guard_ns, default=0)/1e9,
            "timing_scope": "measured host computation; compatibility runtime retains declared simulation clock",
            "nominal_plan_sha256": _trajectory_hash(nominal),
            "physical_path_sha256": _trajectory_hash(robot),
            "trace": trace, "robot_trajectory": robot, **score}


def compact_result(e, result, *, query_action=0, start=None, query_cost=None, include_trace=False):
    row = {k: v for k, v in result.items() if k not in ("trace", "robot_trajectory", "distinct_used_capture_ids")}
    qcost = [0., .05, .30][query_action] if query_cost is None else float(query_cost)
    terminal = {"completed": 0., "deferred": 1., "safe_abort": 1.10, "failed": 20.}[result["outcome"]]
    row.update(parent=int(e.seed), domain=e.domain, case=int(e.case), action=int(query_action),
               start=float(e.query_starts[query_action]) if start is None else float(start),
               query_cost=qcost, completed=result["outcome"] == "completed",
               loss=terminal+qcost+.005*result["observations_used"]+.001*result["guard_checks"],
               obstacle_path_sha256=_trajectory_hash(e.obstacle))
    if include_trace:
        row["trace"] = result["trace"]
        row["distinct_used_capture_ids"] = result["distinct_used_capture_ids"]
    return row


def _equal_physical_results(a, b):
    pa, pb = a["robot_trajectory"], b["robot_trajectory"]
    k = np.unique(np.r_[pa.knots, pb.knots])
    ap, av, _ = pa.state(k)
    bp, bv, _ = pb.state(k)
    difference = float(max(np.max(np.abs(ap-bp)), np.max(np.abs(av-bv))))
    return {"same_outcome": a["outcome"] == b["outcome"],
            "same_started": a["started"] == b["started"],
            "maximum_position_velocity_difference": difference,
            "same_physical_path": bool(difference <= 1e-12)}


def query_diagnostics(episode, config=None, *, include_traces=False):
    """Matched-start content controls plus honest wait-strategy comparisons.

    A hidden reply is still requested and charged. Original cache packets remain
    valid and retain their capture times. The fresh-only control keeps the
    reinterpreted cache; the all-content control uses the original cache.
    """
    e = episode
    config = runtime_config(e.domain) if config is None else config
    banks = [e.observations_for_action(a) for a in range(3)]
    variants = [
        ("fixed_reuse", 0, 0, 0., 0),
        ("reuse_wait_reinterpret", 0, 1, 0., 0),
        ("reinterpret", 1, 1, .05, 1),
        ("reinterpret_content_hidden", 0, 1, .05, 1),
        ("reuse_wait_fresh", 0, 2, 0., 0),
        ("fresh", 2, 2, .30, 2),
        ("fresh_response_hidden", 1, 2, .30, 2),
        ("fresh_all_query_content_hidden", 0, 2, .30, 2),
    ]
    results, rows, reuse_cache = {}, [], {}
    for name, bank, timing, charge, query in variants:
        start = float(e.query_starts[timing])
        key = (bank, timing)
        timing_reused = key in reuse_cache
        if key not in reuse_cache:
            reuse_cache[key] = evaluate_fixed_plan(e.obstacle, banks[bank], start, e.dwell,
                                                   name=name, config=config)
        result = {**reuse_cache[key], "policy": name}
        results[name] = result
        row = compact_result(e, result, query_action=query, start=start,
                             query_cost=charge, include_trace=include_traces)
        row["observation_bank_sha256"] = observation_hash(banks[bank])
        row["bank_query_source"] = bank
        row["host_timing_reused_for_identical_physical_policy"] = timing_reused
        rows.append(row)
    pairs = [("reinterpret", "reinterpret_content_hidden"),
             ("fresh", "fresh_response_hidden"),
             ("fresh", "fresh_all_query_content_hidden")]
    checks = [{"parent": int(e.seed), "domain": e.domain, "left": left, "right": right,
               "same_start": True, "common_stream_unchanged": True,
               "initial_valid_packet_retained": True,
               **_equal_physical_results(results[left], results[right])}
              for left, right in pairs]
    return {"rows": rows, "matched_content_checks": checks,
            "timing_scope": "reuse-immediate versus waiting is the total wait-strategy effect, including different common-stream arrivals; matched-start controls isolate reply content at fixed timing",
            "clock_scope": "v0.8 declared simulation timing; host timings reported separately"}


def actuator_factorial(episode, action=0, *, include_traces=False, repaired=True):
    """Same path, sensors and nominal plan; actual delay x retreat brake 2x2.

    Fixed declaration .04/8 is compared with exactly matched declarations for
    each plant cell. The matched declaration is an evaluator intervention, not
    an estimated online health model or a guarantee for an interval of plants.
    """
    if action not in (0, 1, 2):
        raise ValueError("action must be a query index")
    e = episode
    bank = e.observations_for_action(action)
    rows = []
    for delay in (.04, .10):
        for brake in (8., 4.):
            for repair in ((False, True) if repaired else (False,)):
                name = f"delay_{delay:.2f}_brake_{brake:.0f}_"+("matched_declaration" if repair else "fixed_declaration")
                config = runtime_config("nominal", control_delay_s=delay if repair else .04,
                                        amax=brake if repair else 8.,
                                        actual_control_delay_s=delay, actual_retreat_amax=brake)
                result = evaluate_fixed_plan(e.obstacle, bank, float(e.query_starts[action]),
                                             e.dwell, name=name, config=config, nominal_plan_amax=8.)
                row = compact_result(e, result, query_action=action, include_trace=include_traces)
                row["declaration_matched_to_actual"] = repair
                row["observation_bank_sha256"] = observation_hash(bank)
                rows.append(row)
    return rows


def _controlled_motion(rng, base_domain, factor):
    """Identical latent draws and integration grid; only stated motion limits vary."""
    if factor in ("baseline", "sensor_only", "latency_only"):
        return env._obstacle(rng, base_domain)
    if factor in ("motion_only", "all_environment"):
        return env._obstacle(rng, "out_of_bounds")
    # Isolate speed from acceleration while preserving the original RNG order.
    case = int(rng.integers(0, 4))
    speed_limit = 4. if factor == "speed_only" else (2. if base_domain == "nominal" else 2.5)
    acceleration_limit = 16. if factor == "acceleration_only" else (6. if base_domain == "nominal" else 8.)
    velocity_multiplier = 2.8 if factor == "speed_only" else (1. if base_domain == "nominal" else 1.4)
    angle = rng.uniform(-np.pi, np.pi)
    unit = np.array([np.cos(angle), np.sin(angle), 0.])
    z = float(rng.uniform(-.06, .06))
    ranges = [(0.75, 2.4), (.8, 2.5), (1., 2.5), (.15, .5)]
    radius = float(rng.uniform(*ranges[case]))
    knots = np.linspace(-2.5, 5., 151)
    speed = 0.
    if case == 1:
        speed = -float(rng.uniform(.15, .85))*velocity_multiplier
    elif case == 3:
        speed = float(rng.uniform(.25, .70))*velocity_multiplier
    speed = float(np.clip(speed, -speed_limit, speed_limit))
    onset = float(rng.uniform(-.3, 2.2))
    duration = float(rng.uniform(.8, 1.5))
    p, v = np.empty((151, 3)), np.empty((151, 3))
    a = np.zeros((150, 3))
    p[0], v[0] = unit*(radius+speed*knots[0])+[0., 0., z], unit*speed
    for j, dt in enumerate(np.diff(knots)):
        if case == 2:
            target = 0. if knots[j] >= onset and knots[j] < onset+duration else radius
            radial, old = float(p[j]@unit), float(v[j]@unit)
            desired = float(np.clip(4.*(target-radial), -speed_limit, speed_limit))
            acceleration = np.clip((desired-old)/dt, -acceleration_limit, acceleration_limit)
            new = float(np.clip(old+acceleration*dt, -speed_limit, speed_limit))
            a[j] = unit*((new-old)/dt)
        p[j+1] = p[j]+v[j]*dt+.5*a[j]*dt*dt
        v[j+1] = v[j]+a[j]*dt
    path = PiecewiseTrajectory(knots, p, v, a)
    vmax, amax = float(np.linalg.norm(v, axis=1).max()), float(np.linalg.norm(a, axis=1).max())
    return case, path, unit, {
        "maximum_true_speed": vmax, "maximum_true_acceleration": amax,
        "maximum_absolute_z": float(np.abs(p[:, 2]).max()),
        "declared_speed_bound_violated": vmax > 2.5+1e-10,
        "declared_slab_bound_violated": False,
        "generator_speed_limit": speed_limit, "generator_acceleration_limit": acceleration_limit,
        "constant_velocity_multiplier": velocity_multiplier,
        "onset_ground_truth_only": onset if case == 2 else None,
        "return_event_ground_truth_only": onset+duration if case == 2 else None,
        "nominal_radius_parameter": radius,
        "note": "Speed-only changes speed saturation and the sampled constant-speed scale; acceleration-only changes acceleration saturation. Latent uniform draws remain paired.",
    }


def _measurement(rng, truth, unit, map_error, map_bound, base_domain, noise_multiplier):
    quality = float(rng.uniform(.35, 1.))
    view = float(rng.uniform(0., 1.)+(.8 if base_domain != "nominal" else 0.))
    bias = .025+.04*view*view+.03*(1.-quality)
    noise = rng.uniform(-.025, .025, 3)*noise_multiplier
    cue_noise = rng.uniform(-.01, .01, 3)*noise_multiplier
    raw = truth+map_error+unit*bias+noise
    cue = -.75*unit*bias+cue_noise
    corrected = raw+cue
    bound = math.sqrt(3)*map_bound+.25*bias+math.sqrt(3)*(.025+.01)
    error = float(np.linalg.norm(corrected-truth))
    return {"raw": raw, "cue": cue, "corrected": corrected, "quality": quality,
            "view": view, "error_radius": bound, "actual_error_for_audit": error,
            "bound_miss_for_audit": error > bound+1e-12}


def make_factor_episode(seed, base_domain="joint_shift", factor="baseline", *, with_labels=False):
    """Counterfactual generator with independent path/map/query/stream RNGs.

    baseline is numerically identical to v0.8 generate_episode for known domains.
    Sensor-only doubles measurement/cue noise with quality/view, map, motion and
    arrival times fixed. Latency-only doubles common-stream delay, not noise.
    all_environment combines the v0.8 out-of-bounds motion and noise while
    retaining the base domain's view and latency. For joint_shift it reproduces
    v0.8 stress observations/path, before any actuator intervention.
    """
    if base_domain not in ("nominal", "joint_shift") or factor not in FACTORS:
        raise ValueError("Unknown factor or unsupported base domain")
    path_rng, map_rng, query_rng, stream_rng = [np.random.default_rng(s) for s in np.random.SeedSequence(int(seed)).spawn(4)]
    case, obstacle, unit, motion = _controlled_motion(path_rng, base_domain, factor)
    old_error, revised_error, map_diag = env._pose_graph(map_rng)
    noise_multiplier = 2. if factor in ("sensor_only", "all_environment") else 1.
    age = float(query_rng.uniform(.2, 1.6))
    times = np.array([-age, -age-.2, -age-.4])
    node_times = np.interp(np.arange(9), [0, 3, 4, 5, 8], [-age-1., times[2], times[1], times[0], -.05])
    map_diag.update(node_observed_at=node_times.tolist(),
                    odom_edge_available_at=(node_times[1:]+.01).tolist(),
                    final_closure_available_at=-.04, revised_map_result_available_at=0.,
                    cache_reprojection_available_at=.08, all_map_inputs_available_before_revision=True,
                    cache_node_alignment=True,
                    timestamp_scope="declared paired simulated event schedule")
    dispatch = float(query_rng.uniform(.03, .25))
    starts = np.array([0., .08, .5])+dispatch
    dwell = float(query_rng.uniform(.2, 1.))
    raw_history, revised_history, cache, revised_cache, audit = [], [], [], [], []
    for j, node in enumerate((5, 4, 3)):
        truth = obstacle.position(times[j])
        raw = _measurement(query_rng, truth, unit, old_error[node], env._OLD_COORDINATE_BOUNDS[node], base_domain, noise_multiplier)
        revised = dict(raw)
        revised["raw"] = raw["raw"]+revised_error[node]-old_error[node]
        revised["corrected"] = revised["raw"]+raw["cue"]
        revised["error_radius"] = raw["error_radius"]+math.sqrt(3)*(env._NEW_COORDINATE_BOUNDS[node]-env._OLD_COORDINATE_BOUNDS[node])
        revised["actual_error_for_audit"] = float(np.linalg.norm(revised["corrected"]-truth))
        revised["bound_miss_for_audit"] = revised["actual_error_for_audit"] > revised["error_radius"]+1e-12
        cid = f"episode-{seed}-cache-{j}"
        cache.append(env._obs(cid, times[j], times[j]+.02, raw))
        revised_cache.append(env._obs(cid, times[j], .08, revised))
        raw_history.append(raw)
        revised_history.append(revised)
        audit.extend((raw, revised))
    fresh = _measurement(query_rng, obstacle.position(.4), unit, revised_error[8],
                         env._NEW_COORDINATE_BOUNDS[8], base_domain, noise_multiplier)
    fresh_obs = env._obs(f"episode-{seed}-query-fresh", .4, .5, fresh)
    audit.append(fresh)
    histories = (raw_history, revised_history, [fresh, revised_history[0], revised_history[1]])
    capture_times = (times, times, np.array([.4, times[0], times[1]]))
    revision_norm = float(np.linalg.norm(revised_error[5]-old_error[5]))
    post = np.stack([env._features(histories[a], capture_times[a], starts[a], dwell, revision_norm, a) for a in range(3)])
    post.setflags(write=False)
    pre = post[0].copy()
    pre.setflags(write=False)
    observations = cache+revised_cache
    latency_lo, latency_hi = (.04, .08) if base_domain == "nominal" else (.06, .12)
    latency_multiplier = 2. if factor == "latency_only" else 1.
    stream_misses = 0
    for j, capture in enumerate(np.linspace(0., 5., 101)):
        measured = _measurement(stream_rng, obstacle.position(capture), unit, revised_error[8],
                                env._NEW_COORDINATE_BOUNDS[8], base_domain, noise_multiplier)
        delay = float(stream_rng.uniform(latency_lo, latency_hi))*latency_multiplier
        observations.append(env._obs(f"episode-{seed}-stream-{j}", capture, capture+delay, measured))
        audit.append(measured)
        stream_misses += int(measured["bound_miss_for_audit"])
    obs_tuple = tuple(sorted(observations, key=lambda o: (o.available_at, o.captured_at, o.capture_id)))
    q_histories = (tuple(cache), tuple(revised_cache), (fresh_obs, revised_cache[0], revised_cache[1]))
    labels = env.nominal_labels(obstacle, starts, dwell) if with_labels else (None, None, None)
    sensor = {"audited_interpretations": len(audit), "physical_capture_count": 105,
              "bound_miss_count": sum(int(m["bound_miss_for_audit"]) for m in audit),
              "stream_bound_miss_count": stream_misses,
              "maximum_actual_error": max(m["actual_error_for_audit"] for m in audit),
              "maximum_declared_error_radius": max(m["error_radius"] for m in audit),
              "cache_capture_times": times.tolist(), "fresh_captured_at": .4,
              "fresh_available_at": .5, "dispatch": dispatch,
              "diagnostic_noise_multiplier": noise_multiplier,
              "diagnostic_latency_multiplier": latency_multiplier,
              "note": "Ground-truth diagnostics are not controller inputs."}
    motion.update(diagnostic_factor=factor, paired_base_domain=base_domain,
                  independent_rng_streams=["path", "map", "query", "common_stream"])
    return env.Episode(int(seed), base_domain, case, obstacle, obs_tuple, fresh_obs,
                       q_histories, pre, post, starts, dwell, *labels, 5.-starts,
                       map_diag, sensor, motion)
