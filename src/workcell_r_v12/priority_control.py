"""Registered simulated control experiment. Command code receives only the transport view."""
from dataclasses import replace
from time import perf_counter
import numpy as np

from workcell_r_v08.physics import PiecewiseTrajectory, motion_duration
from workcell_r_v10.state_bounds import relative_error_radius
from . import supervisor
from .contracts import EvidenceContext, PermitLease
from .controller import continuous_bound, guard_retreat_at
from .global_viability import CFG, ENVELOPE, HOME, STAGE, LIMIT, DOWN, UP, build_plan
from .global_viability_episode import causal_snapshot

STEP = CFG.interval_s + CFG.planning_budget_s
EXPIRY = CFG.horizon + 1.
PAD = 1e-9
DIRECTIONS = np.column_stack((np.cos(np.arange(16)*np.pi/8), np.sin(np.arange(16)*np.pi/8)))
DIRECTIONS /= np.maximum(1., np.linalg.norm(DIRECTIONS, axis=1))[:, None]
# Faster descent first, with a complete fixed profile retained at all inspections.
PROFILES = tuple((d, u) for d in sorted(DOWN, reverse=True) for u in sorted(UP, reverse=True))

class Projected:
    def __init__(self, base, x, v):
        self.base, self.x, self.v = base, x, v

    def __getattr__(self, name):
        return getattr(self.base, name)

    def distance_lower(self, robot, when):
        robot = np.atleast_2d(robot)
        h = np.atleast_1d(when) - self.now
        if np.min(h) < -PAD:
            raise ValueError("Projection requested before the snapshot")
        h = np.maximum(h, 0.)[:, None]
        a, cap = self.acceleration_bound, self.speed_bound
        ramp = np.minimum(h, np.maximum(0., (self.v + cap)/a))
        disp = self.v*ramp - .5*a*ramp**2 - cap*(h-ramp)
        separation = np.maximum(0., (self.x + disp - robot[:, :2] @ DIRECTIONS.T - PAD).max(axis=1))
        projected = np.hypot(separation, np.maximum(0., np.abs(robot[:, 2])-self.slab_bound))
        return np.maximum(self.base.distance_lower(robot, when), projected - PAD)

def coupled(base):
    if not base.valid:
        return base
    packets = base.packets
    age = np.array([base.now-p.observation.captured_at for p in packets])
    y = np.array([p.observation.position[:2] for p in packets]) @ DIRECTIONS.T
    cap, a = base.speed_bound, base.acceleration_bound
    error = np.array([p.observation.error_radius for p in packets]) + .5*a*age**2 + PAD
    lo, hi = y-error[:, None], y+error[:, None]
    vl, vh = np.full(len(DIRECTIONS), -cap), np.full(len(DIRECTIONS), cap)
    for i, old in enumerate(packets):
        for j in range(i+1,len(packets)):
            dt = age[i]-age[j]
            if dt < 1e-7:
                continue
            # Intersection of position strips with a shared current velocity.
            vh = np.minimum(vh,(hi[j]-lo[i])/dt + PAD)
            vl = np.maximum(vl,(lo[j]-hi[i])/dt - PAD)
            radius = relative_error_radius(old, packets[j], True)/dt + a*(age[j]+.5*dt) + PAD
            secant = (y[j]-y[i])/dt
            vh, vl = np.minimum(vh,secant+radius), np.maximum(vl,secant-radius)
    if np.any(vl>vh+PAD):
        return replace(base, valid=False, reason="joint_support_empty")
    return Projected(base, np.max(lo + age[:, None]*(vl-PAD), axis=0)-PAD, vl-PAD)

class Transport:
    def __init__(self, observations):
        self.inbox = sorted(observations, key=lambda o:o.available_at)
        self.cursor, self.arrived, self.future = 0, [], 0

    def at(self, t, method):
        while self.cursor < len(self.inbox) and self.inbox[self.cursor].available_at <= t:
            o = self.inbox[self.cursor]
            if o.captured_at > t:
                raise ValueError("Future packet")
            self.arrived.append(replace(o,error_radius=o.error_radius+ENVELOPE.sensor_support_inflation))
            self.cursor += 1
        base = causal_snapshot(self.arrived,t)
        return method(base) if base.valid else base

def context(state):
    epoch=state.packets[-1].map_version if state.packets else 'no-map'
    return EvidenceContext(state,epoch,'synthetic-axis','sim-clock',EXPIRY,ENVELOPE.digest)

def snapshot_covers(plan, state, now, end, dwell_end):
    # A single failed point is enough to reject this certificate. It is never
    # treated as proof of physical unreachability.
    if state.distance_lower([[0.,0.,0.]],[dwell_end])[0] < LIMIT:
        return False
    if continuous_bound(plan,now,end,state,CFG)['lower_margin']<CFG.required_margin:
        return False
    k=0
    while (t:=now+k*STEP)<end:
        if not guard_retreat_at(plan,now,state,CFG,t+STEP+CFG.planning_budget_s)['allowed']:
            return False
        k+=1
    return True

def run_controller(observations, start, dwell, method, strategy):
    transport=Transport(observations)
    plan=PiecewiseTrajectory.stationary(0.,CFG.horizon,[0.,0.,HOME])
    phase='home'
    started=committed=False
    fallback=covered_until=finish=None
    last_lease=None
    audit=[]
    k=0
    while (now:=start+k*STEP) < CFG.horizon-PAD:
        k+=1
        begin=perf_counter()
        release=now+CFG.planning_budget_s
        if phase=='task' and finish<=release+PAD and finish<=covered_until+PAD:
            break
        if phase=='stage' and now>=finish-PAD:
            phase='hold'
        state=transport.at(now,method)
        before=transport.cursor
        ctx=context(state)
        row=dict(t=now, phase=phase, valid=bool(state.valid), reason=state.reason,
                 packet_count=before, captured=state.latest.captured_at if state.latest else None,
                 available=state.latest.available_at if state.latest else None,
                 planning_calls=0, permitted=False, release=None, models=0, profiles=0,
                 blocked_snapshot=0, cleared_snapshot=0, min_margin=None)
        candidates=[]
        if phase=='home' and state.valid:
            candidate,end=build_plan(plan,release,'stage',dwell)
            candidates.append(('stage',candidate,end))
        deadline=False
        if phase=='hold' and state.valid:
            feasible_profiles=0
            for down,up in PROFILES:
                arrival=release+motion_duration(STAGE,CFG.nominal_amax,down)
                dwell_end=arrival+dwell
                end=dwell_end+motion_duration(HOME,CFG.nominal_amax,up)
                if end>CFG.task_deadline-PAD:
                    continue
                feasible_profiles+=1
                if strategy=='latched' and state.distance_lower([[0.,0.,0.]],[dwell_end])[0]<LIMIT:
                    row['blocked_snapshot']+=1
                    continue
                candidate,end=build_plan(plan,release,'commit',dwell,(down,up))
                if strategy=='latched' and not snapshot_covers(candidate,state,now,end,dwell_end):
                    row['blocked_snapshot']+=1
                    continue
                row['cleared_snapshot']+=int(strategy=='latched')
                candidates.append(('task',candidate,end))
            deadline=feasible_profiles==0
        if phase!='home' and not deadline:
            candidates.append((phase,plan,finish))
        pending=[]
        for target,candidate,end in candidates:
            if not state.valid:
                break
            row['profiles']+=int(target=='task' and phase=='hold')
            lease, rec=supervisor.evaluate_with_guard(ctx,candidate,now,CFG,ENVELOPE)
            row['planning_calls']+=1
            row['last_guard']=rec['reason']
            row['min_margin']=rec['lower_margin']
            if isinstance(lease,PermitLease):
                pending=[target,candidate,end,lease]
                break
        # Re-read the live estimator and clock even when the planning result denied.
        fresh=transport.at(release,method)
        freshctx=context(fresh)
        row.update(new_arrivals=transport.cursor-before, release_reason=fresh.reason,
                   new_epoch=(freshctx.map_epoch!=ctx.map_epoch), fresh_valid=bool(fresh.valid),
                   latest_release_available=fresh.latest.available_at if fresh.latest else None)
        if pending:
            target,candidate,end,lease=pending
            allowed=supervisor.permit_is_current(lease,freshctx,candidate,release)
            row['release_check']=bool(allowed)
            if allowed:
                if lease.catalog_evaluated!=len(ENVELOPE.actuator_models):
                    raise AssertionError("Incomplete backup on release")
                if last_lease and abs(last_lease.fallback_issue_deadline-release)>1e-8:
                    raise AssertionError("Gap between permission windows")
                plan,phase,finish,last_lease=candidate,target,end,lease
                started=True
                committed|=target=='task'
                covered_until=lease.fallback_issue_deadline
                row.update(permitted=True, release=release, models=lease.catalog_evaluated,
                           deadline=covered_until, path=lease.plan_hash)
        if not row['permitted'] and last_lease is not None:
            if abs(last_lease.fallback_issue_deadline-release)>1e-8:
                raise AssertionError("Backup issue differs from last proved time")
            fallback=last_lease.fallback_issue_deadline
            row['fallback']=fallback
        row['wall_ms']=(perf_counter()-begin)*1000
        audit.append(row)
        if fallback is not None or (deadline and phase=='home'):
            break
    done=bool(committed and fallback is None and finish<=CFG.task_deadline+PAD and finish<=covered_until+PAD)
    if started and not done and fallback is None:
        raise AssertionError("Uncovered terminal state")
    return dict(started=started,committed=committed,outcome='completed' if done else
                'safe_abort' if started else 'deferred', fallback_command=fallback, 
                task_finished_at=finish if done else None, trace=audit),plan
