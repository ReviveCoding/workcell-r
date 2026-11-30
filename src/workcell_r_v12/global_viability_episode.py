"""Causal development rollout. The caller scores the returned trajectory after control."""
from __future__ import annotations

from dataclasses import asdict, replace
from time import perf_counter

from workcell_r_v08.physics import PiecewiseTrajectory, retreat_robot
from . import supervisor
from .contracts import EvidenceContext, PermitLease
from .global_viability import (
    CAP, CFG, EMPTY, ENVELOPE, EPS, HOME, LIMIT, STAGE, UNKNOWN, VIABLE, Grid, Support,
    build_plan, catalog_predecessor, crossing_cut, digest, registration, task_predecessors,
    work_plane_witness,
)
from .state_bounds import build_state, observed_motion_consistency, tighten_state


def causal_snapshot(arrived, now):
    if any(o.available_at > now or o.captured_at > now for o in arrived):
        raise ValueError("Unarrived evidence supplied to the controller")
    state = build_state(arrived, now, speed_bound=ENVELOPE.obstacle_speed,
                        acceleration_bound=ENVELOPE.obstacle_acceleration,
                        slab_bound=ENVELOPE.obstacle_z, max_history=CFG.max_history)
    if state.valid and now - state.latest.captured_at > CFG.max_capture_age_s + 1e-12:
        return replace(state, valid=False, reason="latest_stale")
    if state.valid:
        valid, reason = observed_motion_consistency(state)
        if not valid:
            return replace(state, valid=False, reason=reason)
        return tighten_state(state, blocking_distance=LIMIT + (CAP+4)*CFG.coarse_step_s/2)
    return state


def guard(plan, state, entry):
    epoch = state.packets[-1].map_version if state.packets else "no-map"
    expiry = CFG.horizon + 2*CFG.planning_budget_s + CFG.interval_s + max(d for d, _ in ENVELOPE.actuator_models)
    ctx = EvidenceContext(state, epoch, "synthetic-axis", "sim-clock", expiry, ENVELOPE.digest)
    lease, record = supervisor.evaluate_with_guard(ctx, plan, state.now, CFG, ENVELOPE,
        monitor_interval=CFG.interval_s, total_compute_budget=CFG.planning_budget_s)
    allowed = isinstance(lease, PermitLease) and supervisor.permit_is_current(
        lease, ctx, plan, lease.released_at)
    entry["guards"].append(dict(plan=supervisor.plan_hash(plan), allowed=allowed,
        reason=record["reason"], map_epoch=epoch, frame=ctx.frame_epoch, clock=ctx.clock_epoch,
        envelope=ENVELOPE.digest, backup_family=record["actuator_bounds"],
        catalog_total=record["catalog_total"], evidence_expiry=expiry,
        release=lease.released_at if allowed else None,
        next_inspection=lease.next_inspection_deadline if allowed else None,
        fallback_issue=lease.fallback_issue_deadline if allowed else None))
    return allowed


def trajectory_record(plan):
    return {name: values.tolist() for name, values in vars(plan).items()}


def rollout(observations, start, dwell, grid=Grid()):
    """No episode, case, plant realization, truth, or outcome enters decisions.

    The transport exposes packets by available_at. A single immutable capture
    bank preserves the exact history used by the snapshot and supervisor.
    """
    if not (0 <= start < CFG.horizon and .2 <= dwell <= 1.):
        raise ValueError("Start or dwell outside the registered task")
    inbox = sorted(observations, key=lambda o: o.available_at)
    cursor, arrived = 0, []
    robot = PiecewiseTrajectory.stationary(0., CFG.horizon, [0., 0., HOME])
    phase, finish, outcome = "home", 0., "deferred"
    trace, bank, timings, paths = [], {}, [], {}
    stage_at = commit_at = fallback = None
    started = False
    k = 0
    while (now := start + k*(CFG.interval_s+CFG.planning_budget_s)) < CFG.horizon:
        k += 1
        begin = perf_counter()
        release = now + CFG.planning_budget_s
        while cursor < len(inbox) and inbox[cursor].available_at <= now:
            o = inbox[cursor]
            arrived.append(replace(o, error_radius=o.error_radius + ENVELOPE.sensor_support_inflation))
            cursor += 1
        state = causal_snapshot(arrived, now)
        refs = []
        for packet in state.packets:
            obs = packet.observation
            key = f"{obs.capture_id}@{float(obs.available_at)!r}"
            refs.append(key)
            if key not in bank:
                bank[key] = dict(id=obs.capture_id, captured_at=obs.captured_at,
                    available_at=obs.available_at, position=obs.position.tolist(),
                    inflated_radius=obs.error_radius, map_epoch=packet.map_version)
        support = Support.project(state) if state.valid else None
        cut = crossing_cut(now, dwell, support)
        z, vel, _ = robot.state(now)
        if phase == "stage" and now >= finish:
            phase = "protected_hold"
            stage_at = finish
        if phase == "commit" and now >= finish:
            phase, outcome = "done", "completed"
        entry = dict(at=now, remaining=CFG.task_deadline-now, phase=phase, z=float(z[2]),
                     vz=float(vel[2]), protected=bool(abs(vel[2]) <= EPS and z[2]-ENVELOPE.obstacle_z >= LIMIT),
                     actuator_support=ENVELOPE.digest, packets=refs, valid=state.valid,
                     state_reason=state.reason, support=asdict(support) if support else None,
                     cut=cut, guards=[], viable_profiles=[])
        trace.append(entry)
        if cut and cut["kind"] == "mandatory_return_crossing" and cut["z"] == 0:
            entry["original_ball_witness"] = work_plane_witness(state, cut["earliest"])
        if arrived:
            latest = max(arrived, key=lambda o: (o.captured_at, o.available_at, o.capture_id))
            entry["latest_arrival_used_by_estimator"] = dict(id=latest.capture_id,
                captured_at=latest.captured_at, available_at=latest.available_at, valid=latest.valid)
        if phase == "done":
            timings.append(perf_counter()-begin)
            break
        if phase == "aborting":
            # Certificate-only inspection of the fixed launch clock. The plant
            # response is applied by the evaluator once the controller returns.
            entry.update(phase="post_abort_audit", z=None, vz=None, protected=None)
            timings.append(perf_counter()-begin)
            if cut and cut["kind"] == "deadline":
                break
            continue

        at_rest = phase in ("home", "protected_hold")
        accepted = False
        if at_rest and cut is None:
            profiles, stats = task_predecessors(float(z[2]), release, dwell, support, grid)
            entry.update(nominal_profiles=profiles, search=stats, catalog_search=[])
            for profile in sorted(profiles, key=lambda p: (-p[0], -p[1])):
                candidate, end = build_plan(robot, release, "commit", dwell, profile)
                safe, branches = catalog_predecessor(candidate, now, end, support, grid)
                entry["catalog_search"].append(dict(profile=profile, safe=safe, **branches))
                if not safe:
                    continue
                entry["viable_profiles"].append(profile)
                if guard(candidate, state, entry):
                    robot, finish, phase = candidate, end, "commit"
                    commit_at, started, accepted = release, True, True
                    break
        if phase == "home" and not accepted and state.valid and not (cut and cut["kind"] == "deadline"):
            candidate, end = build_plan(robot, release, "stage", dwell)
            if guard(candidate, state, entry):
                robot, finish, phase = candidate, end, "stage"
                started = accepted = True
        if accepted:
            paths[supervisor.plan_hash(robot)] = trajectory_record(robot)
        elif phase != "home":
            leave_stage = phase == "protected_hold" and cut and cut["kind"] == "deadline"
            if leave_stage or not guard(robot, state, entry):
                # Last accepted lease already covered this command and every
                # catalog branch. Rejection never permits continued motion.
                fallback = min(release, CFG.horizon)
                entry["fallback_command"] = fallback
                phase, outcome = "aborting", "safe_abort"
        timings.append(perf_counter()-begin)
        if cut and cut["kind"] == "deadline" and phase in ("home", "aborting"):
            break
    if phase == "commit" and finish <= CFG.horizon:
        outcome = "completed"
    if started and outcome == "deferred":
        raise RuntimeError("Nonterminal movement")
    proof = bool(trace[-1]["cut"] and trace[-1]["cut"]["kind"] == "deadline"
                 and all(t["cut"] is not None for t in trace))
    classification = VIABLE if outcome == "completed" else EMPTY if proof else UNKNOWN
    reason = {VIABLE: "supervised_full_task", EMPTY: "every_launch_tick_excluded",
              UNKNOWN: "no_complete_witness_or_covering_cut"}[classification]
    record = dict(registration=registration(grid), start=start, dwell=dwell,
        classification=classification, reason=reason, started=started, outcome=outcome,
        earliest_viable_commit=commit_at if classification == VIABLE else None,
        first_released_commit=commit_at, staging_state=None if stage_at is None else
        dict(at=stage_at, z=STAGE, vz=0., phase="protected_hold"),
        task_finished_at=finish if outcome == "completed" else None,
        paths=paths, selected_path=supervisor.plan_hash(robot) if started else None,
        fallback_command=fallback, packets=bank, trace=trace)
    return record, robot, timings


def score(record, robot, obstacle, plant):
    """Evaluator-only realized fallback and continuous truth scoring."""
    from workcell_r_v08.physics import continuous_clearance
    issued = record["fallback_command"]
    backup = None
    if issued is not None:
        delay, accel = plant
        applied = min(CFG.horizon, issued + delay)
        robot, home = retreat_robot(robot, applied, horizon=CFG.horizon, home_z=HOME,
                                    amax=accel, vmax=CFG.backup_speed)
        backup = dict(applied=applied, home=home, model=plant, path=trajectory_record(robot))
    p, v, _ = robot.state(CFG.horizon)
    if abs(p[2]-HOME) > EPS or abs(v[2]) > EPS:
        raise RuntimeError("Missing terminal home")
    result = continuous_clearance(robot, obstacle, start=0., end=CFG.horizon, radius=CFG.radius)
    record.update(backup_path=backup, minimum_clearance_margin=result["minimum_margin"])
    if result["failed"]:
        record.update(outcome="failed", classification=UNKNOWN, earliest_viable_commit=None,
                      reason="scored_clearance_failure")
    record["certificate_digest"] = digest(record)
