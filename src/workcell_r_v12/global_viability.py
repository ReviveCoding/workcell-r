"""Backward task reachability on the vertical axis with a latched radial support.

The negative certificate is a necessary crossing condition, independent of the
sampled action set. Only supervisor leases can authorize a simulated command.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math

import numpy as np

from workcell_r_v08.physics import _Builder, _rest_move, motion_duration
from .actuator_episode import FIXTURE_ENVELOPE as ENVELOPE
from .feasibility_v12 import config
from .state_bounds import obstacle_speed_upper

VERSION = "global-viability-v2/radial-snapshot-1"
CFG = config("nominal")
HOME = CFG.home_z
STAGE = .53
CAP = 1.6
DOWN = (.4, .6, .8, 1.2, CAP)
UP = (.8, 1.2, CAP)
EPS = 1e-9
LIMIT = CFG.radius + CFG.required_margin
VIABLE = "VIABLE"
EMPTY = "INFEASIBLE_WITHIN_REGISTERED_ABSTRACTION"
UNKNOWN = "NUMERICALLY_UNRESOLVED"


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class Grid:
    dz: float = .01
    dv: float = .1
    dt: float = .02
    refinement: int = 4

    def __post_init__(self):
        if (not all(math.isfinite(x) and x > 0 for x in (self.dz, self.dv, self.dt))
                or self.refinement not in (1, 2, 4, 8)):
            raise ValueError("Invalid cell resolution")


@dataclass(frozen=True)
class Support:
    at: float
    gap: float
    speed: float

    def __post_init__(self):
        if (not all(math.isfinite(x) for x in (self.at, self.gap, self.speed))
                or self.gap < 0 or not 0 <= self.speed <= ENVELOPE.obstacle_speed):
            raise ValueError("Invalid projected obstacle support")

    @classmethod
    def project(cls, state):
        if not state.valid or (state.speed_bound, state.acceleration_bound, state.slab_bound) != (
                ENVELOPE.obstacle_speed, ENVELOPE.obstacle_acceleration, ENVELOPE.obstacle_z):
            raise ValueError("Expected valid full-envelope evidence")
        centers, radii = state.centers_radii([state.now])
        gap = float((np.linalg.norm(centers[:, 0, :2], axis=1) - radii[:, 0]).max())
        speed = float(obstacle_speed_upper(state, [state.now])[0])
        return cls(state.now, max(0., gap - EPS), min(ENVELOPE.obstacle_speed, speed + EPS))

    def radial(self, when):
        t = np.asarray(when) - self.at
        if np.any(t < -EPS):
            raise ValueError("Cannot project evidence backward")
        t = np.maximum(0., t)
        accel, cap = ENVELOPE.obstacle_acceleration, ENVELOPE.obstacle_speed
        ramp = np.minimum(t, (cap - self.speed) / accel)
        travel = self.speed * ramp + .5 * accel * ramp**2 + cap * (t - ramp)
        return np.maximum(0., self.gap - travel)

    def distance(self, z, when):
        return np.hypot(self.radial(when), np.maximum(0., np.abs(z) - ENVELOPE.obstacle_z))


def crossing_cut(now, dwell, support):
    """Outer predecessor test, granting a free launch at the lowest staging site."""
    release = now + CFG.planning_budget_s
    arrival = release + motion_duration(STAGE, CFG.nominal_amax, CAP)
    home = arrival + dwell + motion_duration(HOME, CFG.nominal_amax, CAP)
    if home - EPS > CFG.task_deadline:
        return dict(kind="deadline", earliest_home=home)
    if support is None:
        return dict(kind="invalid_evidence")
    for height in (0., .2, .35):
        # Earliest possible upward crossing from rest. Ignoring the final brake
        # can only make this time earlier, hence the distance upper bound larger.
        a = CFG.nominal_amax
        ramp_distance = CAP**2 / (2*a)
        climb = (math.sqrt(2*height/a) if height <= ramp_distance else
                 CAP/a + (height-ramp_distance)/CAP)
        earliest = arrival + dwell + climb
        upper = float(support.distance(height, earliest - EPS)) + EPS
        if upper < LIMIT:
            return dict(kind="mandatory_return_crossing", z=height, earliest=earliest,
                        distance_upper=upper)
    return None


def work_plane_witness(state, earliest):
    """Sufficient origin membership in every original 3D ball through deadline.

    Each center is affine in time. The derivative of its norm is bounded by
    its speed, while each covering radius has nondecreasing derivative.
    """
    at = earliest - EPS
    centers, radii = state.centers_radii([at])
    slack = float(np.min(radii[:, 0] - np.linalg.norm(centers[:, 0], axis=1))) - EPS
    growth = min([state.speed_bound] + [
        vb.radius + state.acceleration_bound*(at-vb.at) - float(np.linalg.norm(vb.center))
        for vb in state.velocity_balls]) - EPS
    return dict(from_time=at, through=CFG.task_deadline, balls=len(centers),
                min_slack=slack, min_growth=growth, verified=slack >= 0 and growth >= 0)


def edge_status(edge, support, grid, stats):
    """Three-valued test on every continuous quadratic segment in a macro-edge."""
    for i, (start, end) in enumerate(zip(edge.knots[:-1], edge.knots[1:])):
        n = max(1, math.ceil((end-start)/grid.dt))
        ticks = np.linspace(start, end, n+1)
        left, right = ticks[:-1], ticks[1:]
        scale = 1
        while len(left):
            dz, dv = grid.dz/scale, grid.dv/scale
            mid = (left+right)/2
            elapsed = mid-start
            a = edge.accelerations[i, 2]
            v = edge.velocities[i, 2] + a * elapsed
            z = edge.positions[i, 2] + edge.velocities[i, 2]*elapsed + .5*a*elapsed**2
            half = (right-left)/2
            # Acceleration is constant within each knot interval. Outward snap
            # both the maximum speed and the full swept z range to grid faces.
            speed = dv*np.ceil((np.abs(v)+abs(a)*half+EPS)/dv)
            lo = dz*np.floor((z-speed*half-EPS)/dz)
            hi = dz*np.ceil((z+speed*half+EPS)/dz)
            nearest = np.maximum(0., np.maximum(lo, -hi))
            certified = support.distance(nearest, right) - EPS >= LIMIT
            stats["cells"] += len(left)
            if scale > 1:
                stats["refined_cells"] += len(left)
            if np.any(support.distance(z, mid) + EPS < LIMIT):
                return "blocked"
            left, right = left[~certified], right[~certified]
            if len(left) and scale == grid.refinement:
                return "unresolved"
            mids = (left+right)/2
            left, right = np.r_[left, mids], np.r_[mids, right]
            scale *= 2
    return "safe"


def move(start, z, target, speed):
    builder = _Builder(start, [0., 0., z])
    _rest_move(builder, target, CFG.nominal_amax, speed)
    return builder.trajectory()


def task_predecessors(z, release, dwell, support, grid):
    """Sparse acyclic graph. Pull HOME-after-dwell back through return, hold, descent."""
    from workcell_r_v08.physics import PiecewiseTrajectory

    stats = dict(cells=0, refined_cells=0, unresolved_edges=0)
    viable = []

    def safe(edge):
        result = edge_status(edge, support, grid, stats)
        stats["unresolved_edges"] += result == "unresolved"
        return result == "safe"

    for down in DOWN:
        descent = move(release, z, 0., down)
        arrived = float(descent.knots[-1])
        finished = arrived + dwell
        returning = []
        for up in UP:
            ascend = move(finished, 0., HOME, up)
            # A strictly interior deadline avoids roundoff at terminal membership.
            if ascend.knots[-1] <= CFG.task_deadline - EPS and safe(ascend):
                returning.append(up)
        if (returning and safe(PiecewiseTrajectory.stationary(arrived, finished, [0., 0., 0.]))
                and safe(descent)):
            viable.extend((down, up) for up in returning)
    return viable, stats


def build_plan(prefix, release, phase, dwell, profile=None):
    from .controller import _splice
    z = float(prefix.position(release)[2])
    builder = _Builder(release, [0., 0., z])
    if phase == "stage":
        _rest_move(builder, STAGE, CFG.nominal_amax, .6)
    elif phase == "commit":
        down, up = profile
        _rest_move(builder, 0., CFG.nominal_amax, down)
        builder.append(dwell, [0., 0., 0.])
        _rest_move(builder, HOME, CFG.nominal_amax, up)
    else:
        raise ValueError("Unknown movement")
    finish = builder.k[-1]
    builder.append(CFG.horizon - finish, [0., 0., 0.])
    return _splice(prefix, builder.trajectory(), release), finish


def registration(grid):
    return dict(version=VERSION, benchmark="v0.12-g2-global", baseline="v0.12-g2-extended",
                envelope=asdict(ENVELOPE), envelope_digest=ENVELOPE.digest,
                grid=asdict(grid), numerical_pad=EPS, home=HOME, stage=STAGE,
                stage_speed=.6, down=DOWN, up=UP, nominal_amax=CFG.nominal_amax,
                backup_speed=CFG.backup_speed, planning=CFG.planning_budget_s,
                monitor=CFG.interval_s, jitter=0., horizon=CFG.horizon,
                deadline=CFG.task_deadline, dwell="full commanded duration at rest",
                protected="at rest above slab + clearance + margin",
                task_complete="full dwell followed by rest at home by deadline")

def catalog_predecessor(plan, now, finish, support, grid):
    """Intersect the task predecessor with every inspection's fallback predecessor.

    Nominal edges were already certified through rest at home. Check the
    additional post-application suffixes, using only the launch snapshot.
    """
    from workcell_r_v08.physics import PiecewiseTrajectory, retreat_robot

    stats = dict(cells=0, refined_cells=0, branches=0)
    k = 0
    while (inspection := now + k*(CFG.interval_s+CFG.planning_budget_s)) < finish:
        k += 1
        issue = inspection + 2*CFG.planning_budget_s + CFG.interval_s
        for delay, accel in ENVELOPE.actuator_models:
            applied = min(CFG.horizon, issue + delay)
            try:
                branch, home = retreat_robot(plan, applied, horizon=CFG.horizon,
                    home_z=HOME, amax=accel, vmax=CFG.backup_speed)
            except ValueError:
                return False, stats
            stats["branches"] += 1
            if home > applied + 1e-12:
                knots = np.r_[applied, branch.knots[(branch.knots > applied) &
                                                   (branch.knots < home)], home]
                p, v, _ = branch.state(knots)
                _, _, a = branch.state(knots[:-1])
                suffix = PiecewiseTrajectory(knots, p, v, a)
                if edge_status(suffix, support, grid, stats) != "safe":
                    return False, stats
    return True, stats
