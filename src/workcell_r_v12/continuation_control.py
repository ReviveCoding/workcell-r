"""Causal brake/hold/resume control under the unchanged global physical envelope.

Every issued path keeps the already permitted prefix. Utility uses only arrived
state forecasts; authorization is exclusively the existing full-catalog guard.
"""
from __future__ import annotations

from time import perf_counter
import math
import numpy as np

from workcell_r_v08.physics import PiecewiseTrajectory, _Builder, _rest_move
from .controller import _splice
from . import supervisor
from .contracts import PermitLease
from .global_viability import CFG, ENVELOPE, HOME, STAGE, build_plan
from .priority_control import Transport, coupled, context, STEP, PAD, PROFILES

VERSION = "causal-brake-resume-v1"
BRAKE_HOLD_S = 0.36
FORECAST_TIME_WEIGHT = 0.05


def move_to_rest(builder, target, speed):
    """Exact 1-D bounded-acceleration connection from an arbitrary velocity."""
    a = CFG.nominal_amax
    z, v = float(builder.p[-1][2]), float(builder.v[-1][2])
    delta = float(target-z)
    if abs(delta) < 1e-10:
        if abs(v) > 1e-8:
            raise ValueError("Moving state at the target cannot teleport to rest")
        return
    sign = math.copysign(1.0, delta)
    u = sign*v
    if u < -1e-10:
        builder.append(-u/a, [0, 0, sign*a])
        u = 0.0
    d = sign*(target-float(builder.p[-1][2]))
    if d < u*u/(2*a)-1e-9:
        raise ValueError("Target lies inside the stopping distance")
    if u > speed+1e-10:
        builder.append((u-speed)/a, [0, 0, -sign*a])
        u = speed
        d = sign*(target-float(builder.p[-1][2]))
    peak = min(speed, math.sqrt(max(0.0, a*d+0.5*u*u)))
    if peak < u-1e-8:
        raise ValueError("Requested speed cannot connect continuously")
    ta = max(0.0, (peak-u)/a)
    cruise_distance = d-(peak*peak-u*u)/(2*a)-peak*peak/(2*a)
    builder.append(ta, [0, 0, sign*a])
    builder.append(max(0.0, cruise_distance)/max(peak, 1e-15), [0, 0, 0])
    builder.append(peak/a, [0, 0, -sign*a])
    if abs(builder.p[-1][2]-target) > 1e-7 or abs(builder.v[-1][2]) > 1e-7:
        raise AssertionError("Inconsistent rest target")


def complete_plan(prefix, release, dwell, profile, *, brake_hold=False):
    """Keep the permitted prefix, then connect to full dwell and rest at home."""
    p, v, _ = prefix.state(release)
    b = _Builder(release, p, v)
    brake_end = None
    if brake_hold:
        vz = float(v[2])
        if abs(vz) > 1e-10:
            b.append(abs(vz)/CFG.nominal_amax,
                     [0, 0, -math.copysign(CFG.nominal_amax, vz)])
        if b.p[-1][2] < -1e-8:
            raise ValueError("Braking would cross the work plane")
        brake_end = b.k[-1]
        b.append(BRAKE_HOLD_S, [0, 0, 0])
    down, up = profile
    move_to_rest(b, 0.0, down)
    arrival = b.k[-1]
    b.append(dwell, [0, 0, 0])
    dwell_end = b.k[-1]
    _rest_move(b, HOME, CFG.nominal_amax, up)
    finish = b.k[-1]
    if finish > CFG.task_deadline-PAD:
        raise ValueError("Full task exceeds the unchanged deadline")
    b.append(CFG.horizon-finish, [0, 0, 0])
    plan = _splice(prefix, b.trajectory(), release)
    if np.min(plan.positions[:, 2]) < -1e-7:
        raise AssertionError("Task plan crosses below the work plane")
    return plan, dict(arrival=arrival, dwell_end=dwell_end, finish=finish,
                      brake_end=brake_end, profile=list(profile))


def utility(plan, state, release, finish):
    """A ranking heuristic. Its result never enters a physical bound."""
    times = np.linspace(release, finish, 25)
    predicted = state.forecast(times)
    margin = np.linalg.norm(plan.position(times)-predicted, axis=1).min()-CFG.radius
    return float(margin-FORECAST_TIME_WEIGHT*(finish-release))


def record_path(plan):
    return {name: arr.tolist() for name, arr in vars(plan).items()}


def run_controller(observations, start, dwell):
    """The controller receives observations, a start time and required dwell only."""
    if not 0 <= start < CFG.horizon or not 0.2 <= dwell <= 1.0:
        raise ValueError("Task parameters outside the registered benchmark")
    transport = Transport(observations)
    plan = PiecewiseTrajectory.stationary(0, CFG.horizon, [0, 0, HOME])
    phase, started, committed = "home", False, False
    last_lease = fallback = covered_until = None
    meta = dict(arrival=None, dwell_end=None, finish=None, brake_end=None, profile=None)
    trace, paths = [], {}
    k = 0
    while (now := start+k*STEP) < CFG.horizon-PAD:
        k += 1
        begun = perf_counter()
        release = now+CFG.planning_budget_s
        if phase == "task" and meta["finish"] <= release+PAD and meta["finish"] <= covered_until+PAD:
            break
        if phase == "stage" and now >= meta["finish"]-PAD:
            phase = "hold"
        state = transport.at(now, coupled)
        before = transport.cursor
        ctx = context(state)
        p, v, _ = plan.state(min(release, CFG.horizon))
        row = dict(t=now, phase=phase, valid=bool(state.valid), reason=state.reason,
                   captured=state.latest.captured_at if state.latest else None,
                   available=state.latest.available_at if state.latest else None,
                   packet_count=before, permitted=False, models=0, release=None,
                   profiles=0, planning_calls=0, blocked_snapshot=0,
                   wall_ms=0.0, action=None, min_margin=None,
                   release_z=float(p[2]), release_vz=float(v[2]))
        candidates = []
        if phase == "home" and state.valid:
            candidate, end = build_plan(plan, release, "stage", dwell)
            candidates.append(("stage", candidate,
                               dict(arrival=None, dwell_end=None, finish=end,
                                    brake_end=None, profile=None), 0.0))
        # Once dwell has actually begun, retain its continuous interval and return.
        task_has_arrived = (phase == "task" and meta["arrival"] <= release+PAD)
        may_replan = phase == "hold" or (phase == "task" and not task_has_arrived)
        if may_replan and state.valid:
            ranked = []
            for profile in PROFILES:
                try:
                    candidate, details = complete_plan(plan, release, dwell, profile)
                except ValueError:
                    continue
                rank = utility(candidate, state, release, details["finish"])
                ranked.append(("task", candidate, details, rank))
            ranked.sort(key=lambda x: (-x[3], x[2]["finish"], x[2]["profile"]))
            candidates.extend(ranked)
            # A physical braking hold can replace a denied downward command.
            # It is a new guarded path, never an extension of an expired lease.
            for profile in PROFILES:
                try:
                    candidate, details = complete_plan(plan, release, dwell, profile, brake_hold=True)
                except ValueError:
                    continue
                candidates.append(("brake_hold", candidate, details,
                                   utility(candidate, state, release, details["finish"])))
                break
        if phase != "home":
            candidates.append(("retain", plan, dict(meta), -1e30))
        pending = None
        seen = set()
        for action, candidate, details, rank in candidates:
            if not state.valid:
                break
            ph = supervisor.plan_hash(candidate)
            if ph in seen:
                continue
            seen.add(ph)
            row["profiles"] += int(action in ("task", "brake_hold"))
            lease, guard = supervisor.evaluate_with_guard(ctx, candidate, now, CFG, ENVELOPE)
            row["planning_calls"] += 1
            row["last_guard"] = guard["reason"]
            row["min_margin"] = guard["lower_margin"]
            if isinstance(lease, PermitLease):
                pending = action, candidate, details, rank, lease, guard
                break
        fresh = transport.at(release, coupled)
        freshctx = context(fresh)
        row.update(new_arrivals=transport.cursor-before, new_epoch=freshctx.map_epoch != ctx.map_epoch,
                   fresh_valid=bool(fresh.valid), release_reason=fresh.reason,
                   latest_release_available=fresh.latest.available_at if fresh.latest else None)
        if pending:
            action, candidate, details, rank, lease, guard = pending
            allowed = supervisor.permit_is_current(lease, freshctx, candidate, release)
            row["release_check"] = bool(allowed)
            if allowed:
                if lease.catalog_evaluated != len(ENVELOPE.actuator_models):
                    raise AssertionError("Incomplete actuator catalog")
                if last_lease and abs(last_lease.fallback_issue_deadline-release) > 1e-8:
                    raise AssertionError("Uncovered interval between leases")
                plan, meta, last_lease = candidate, details, lease
                phase = "stage" if action == "stage" else phase if action == "retain" else "task"
                started = True
                committed |= action in ("task", "brake_hold")
                covered_until = lease.fallback_issue_deadline
                paths[lease.plan_hash] = record_path(plan)
                row.update(permitted=True, action=action, release=release,
                           models=lease.catalog_evaluated, deadline=covered_until,
                           path=lease.plan_hash, utility=rank, finish=meta["finish"],
                           lower_margin=guard["lower_margin"],
                           guard_models=guard["actuator_bounds"])
        if not row["permitted"] and last_lease is not None:
            if abs(last_lease.fallback_issue_deadline-release) > 1e-8:
                raise AssertionError("Fallback issue differs from proved deadline")
            fallback = last_lease.fallback_issue_deadline
            row["fallback"] = fallback
        row["wall_ms"] = (perf_counter()-begun)*1000
        trace.append(row)
        if fallback is not None:
            break
    done = bool(committed and fallback is None and meta["finish"] is not None
                and meta["finish"] <= CFG.task_deadline+PAD and meta["finish"] <= covered_until+PAD)
    if started and not done and fallback is None:
        raise AssertionError("No defined terminal action")
    return dict(version=VERSION, started=started, committed=committed,
                outcome="completed" if done else "safe_abort" if started else "deferred",
                fallback_command=fallback, task_finished_at=meta["finish"] if done else None,
                trace=trace, paths=paths,
                brake_hold_permissions=sum(t["action"] == "brake_hold" for t in trace),
                task_replans=sum(t["action"] == "task" and t["phase"] == "task" for t in trace)), plan
