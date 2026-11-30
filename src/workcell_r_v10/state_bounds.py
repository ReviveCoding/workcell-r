"""Causal bounded state sets with explicit shared synthetic map influences.

Only public construction bounds and arrived Observation packets enter this
module.  The v0.8 pose graph is a synthetic adapter, not a SLAM covariance API.
No episode truth, case, domain, realized map error, or future path is read.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from workcell_r_v08.runtime import Observation


EDGE_BOUNDS = np.r_[np.full(8, .012), .015]
_A = np.eye(8)
_A[np.arange(1, 8), np.arange(7)] = -1.
_A = np.vstack((_A, np.eye(8)[-1]))
_W = 1. / EDGE_BOUNDS**2
_P = np.linalg.solve(_A.T @ (_W[:, None]*_A), _A.T*_W)
OLD_INFLUENCE = np.zeros((9, 9))
for _node in range(1, 9):
    OLD_INFLUENCE[_node, :_node] = 1.
REVISED_INFLUENCE = np.vstack((np.zeros(9), _P))


@dataclass(frozen=True)
class Packet:
    observation: Observation
    map_version: str
    map_influence: np.ndarray
    residual_radius: float

    def __post_init__(self):
        row = np.array(self.map_influence, float, copy=True)
        if row.shape != (9,) or not np.isfinite(row).all():
            raise ValueError('Map influence must be a finite nine-edge row')
        if not np.isfinite(self.residual_radius) or self.residual_radius < 0:
            raise ValueError('Residual support must be nonnegative')
        row.setflags(write=False)
        object.__setattr__(self, 'map_influence', row)


def synthetic_packet(observation: Observation) -> Packet:
    """Adapt explicit v0.8 capture schema to its declared map error model.

    A real SLAM adapter must supply its own justified joint error model.  It
    must not copy this capture-name convention or assume a constant map bias.
    """
    key = observation.capture_id
    if '-stream-' in key or key.endswith('-query-fresh'):
        row = REVISED_INFLUENCE[8]
        version = 'synthetic-revised-node-8'
    elif '-cache-' in key:
        index = int(key.rsplit('-cache-', 1)[1])
        if index not in (0, 1, 2):
            raise ValueError('Unknown synthetic cache index')
        node = (5, 4, 3)[index]
        revised = abs(observation.available_at-.08) < 1e-10
        row = (REVISED_INFLUENCE if revised else OLD_INFLUENCE)[node]
        version = ('synthetic-revised-node-' if revised else 'synthetic-old-node-')+str(node)
    else:
        # Generic external packets receive no cancellation credit.
        row = np.zeros(9)
        version = 'external-independent-residual'
    map_radius = math.sqrt(3.)*float(np.abs(row) @ EDGE_BOUNDS)
    if observation.error_radius < map_radius-1e-10:
        raise ValueError('Packet radius does not contain its declared map support')
    return Packet(observation, version, row, max(0., observation.error_radius-map_radius))


def relative_error_radius(older: Packet, newer: Packet, shared_map: bool=True) -> float:
    if not shared_map:
        return older.observation.error_radius+newer.observation.error_radius
    map_term = math.sqrt(3.)*float(np.abs(newer.map_influence-older.map_influence) @ EDGE_BOUNDS)
    return older.residual_radius+newer.residual_radius+map_term


@dataclass(frozen=True)
class VelocityBall:
    at: float
    center: np.ndarray
    radius: float
    older_capture_id: str
    newer_capture_id: str
    relative_map_radius: float


@dataclass(frozen=True)
class StateBounds:
    now: float
    packets: tuple[Packet, ...]
    velocity_balls: tuple[VelocityBall, ...]
    speed_bound: float
    acceleration_bound: float
    slab_bound: float
    valid: bool
    reason: str

    @property
    def latest(self):
        return self.packets[-1].observation if self.packets else None

    def centers_radii(self, future_times):
        """Intersection of outer balls, each independently covering true p(t)."""
        times = np.atleast_1d(np.asarray(future_times, float))
        if np.any(times < self.now-1e-10):
            raise ValueError('State bounds are only for now and future times')
        if not self.valid:
            raise ValueError('Unavailable or invalid state has no occupancy claim')
        centers, radii = [], []
        # Different old observations can further constrain current occupancy.
        for packet in self.packets:
            o = packet.observation
            age = times-o.captured_at
            centers.append(np.broadcast_to(o.position, (len(times), 3)))
            radii.append(o.error_radius+self.speed_bound*age)
        latest = self.latest
        for vb in self.velocity_balls:
            age = times-vb.at
            centers.append(latest.position+age[:, None]*vb.center)
            radii.append(latest.error_radius+vb.radius*age+.5*self.acceleration_bound*age**2)
        return np.asarray(centers), np.asarray(radii)

    def distance_lower(self, robot_positions, future_times):
        rp = np.atleast_2d(np.asarray(robot_positions, float))
        centers, radii = self.centers_radii(future_times)
        if len(rp) != centers.shape[1]:
            raise ValueError('Position/time lengths differ')
        ball = np.linalg.norm(rp[None, :, :]-centers, axis=-1)-radii
        radial = np.maximum(0., np.linalg.norm(rp[None, :, :2]-centers[:, :, :2], axis=-1)-radii)
        vertical = np.maximum(0., np.abs(rp[:, 2])-self.slab_bound)
        slab_cylinder = np.hypot(radial, vertical[None, :])
        return np.maximum(ball, slab_cylinder).max(axis=0)

    def forecast(self, future_times):
        """A causal heuristic only; this mean forecast is never a safety bound."""
        times = np.atleast_1d(np.asarray(future_times, float))
        if self.latest is None:
            raise ValueError('Missing state')
        if self.velocity_balls:
            vb = min(self.velocity_balls, key=lambda x:x.radius)
            velocity = vb.center.copy()
            norm = float(np.linalg.norm(velocity))
            if norm > self.speed_bound:
                velocity *= self.speed_bound/norm
        else:
            velocity = np.zeros(3)
        return self.latest.position+(times-self.latest.captured_at)[:, None]*velocity


def build_state(observations, now, *, speed_bound=2.5, acceleration_bound=8.,
                slab_bound=.08, joint=True, shared_map=True, max_history=10,
                _packet_cache=None, _velocity_cache=None, _cache_counts=None):
    """Build an information set from arrived packets only.

    If the newest arrived capture is invalid it invalidates the state. Older
    packets cannot silently replace it. Reinterpretations preserve capture age.
    Velocity support follows bounded acceleration and the triangle inequality;
    no Gaussian/independence approximation is made.
    """
    if speed_bound <= 0 or acceleration_bound < 0 or slab_bound < 0 or max_history < 1:
        raise ValueError('Invalid physical/state bounds')
    arrived = [o for o in observations if o.available_at <= now+1e-12]
    if not arrived:
        return StateBounds(now, (), (), speed_bound, acceleration_bound, slab_bound, False, 'missing')
    latest = max(arrived, key=lambda o:(o.captured_at, o.available_at, o.capture_id))
    if latest.captured_at > now+1e-10:
        raise ValueError('Future capture reached state estimator')
    if not latest.valid:
        return StateBounds(now, (), (), speed_bound, acceleration_bound, slab_bound, False, 'latest_invalid')
    # Keep the latest arrived interpretation of each physical capture.
    by_capture = {}
    for o in sorted(arrived, key=lambda x:(x.available_at, x.capture_id)):
        if o.valid:
            by_capture[o.capture_id] = o
    ordered = sorted(by_capture.values(), key=lambda o:(o.captured_at, o.available_at, o.capture_id))
    ordered = ordered[-max_history:] if joint else [latest]
    packets = []
    for o in ordered:
        # Observation is immutable. Cache by object identity within one rollout,
        # never by capture ID alone: a reinterpretation can share that ID.
        key = id(o)
        hit = _packet_cache is not None and key in _packet_cache
        packet = _packet_cache[key] if hit else synthetic_packet(o)
        if _packet_cache is not None:
            _packet_cache[key] = packet
        if _cache_counts is not None:
            _cache_counts['packet_hits' if hit else 'packet_misses'] += 1
        packets.append(packet)
    packets = tuple(packets)
    velocities = []
    if joint and len(packets) > 1:
        newer = packets[-1]
        for older in packets[:-1]:
            gap = newer.observation.captured_at-older.observation.captured_at
            if gap < .075-1e-12:
                continue
            key = (id(older.observation), id(newer.observation), shared_map, acceleration_bound)
            hit = _velocity_cache is not None and key in _velocity_cache
            if hit:
                velocity = _velocity_cache[key]
            else:
                err = relative_error_radius(older, newer, shared_map)
                vv = (newer.observation.position-older.observation.position)/gap
                vv.setflags(write=False)
                map_term = math.sqrt(3.)*float(np.abs(newer.map_influence-older.map_influence) @ EDGE_BOUNDS)
                velocity = VelocityBall(newer.observation.captured_at, vv,
                    err/gap+.5*acceleration_bound*gap, older.observation.capture_id,
                    newer.observation.capture_id, map_term)
                if _velocity_cache is not None:
                    _velocity_cache[key] = velocity
            if _cache_counts is not None:
                _cache_counts['velocity_hits' if hit else 'velocity_misses'] += 1
            velocities.append(velocity)
    return StateBounds(float(now), packets, tuple(velocities), float(speed_bound),
                       float(acceleration_bound), float(slab_bound), True, 'available')


class StateBuilder:
    """Rollout-local cache of immutable packet geometry, not decision outputs.

    Only arrived observations reach build_state's adapters. Every call still
    checks the newest available capture, so invalid and revised observations
    cannot be hidden behind a previous valid state.
    """
    def __init__(self, observations, *, enable_cache=True, **kwargs):
        self.observations = tuple(observations)
        self.kwargs = kwargs
        self.packet_cache = {} if enable_cache else None
        self.velocity_cache = {} if enable_cache else None
        self.counts = dict(packet_hits=0, packet_misses=0, velocity_hits=0, velocity_misses=0)

    def at(self, now):
        return build_state(self.observations, now, **self.kwargs,
            _packet_cache=self.packet_cache, _velocity_cache=self.velocity_cache,
            _cache_counts=self.counts)


def observed_motion_consistency(state, shared_map=True):
    """Necessary consistency checks, not a guarantee about future motion.

    If the declared position-error and motion supports are jointly true, two
    observed positions cannot have a minimum displacement above V*dt, and the
    velocity support balls must intersect each other and the speed ball.
    Passing these necessary checks does not prove nonempty joint support.
    """
    if not state.valid:
        return False, state.reason
    if len(state.packets) > 1:
        newer = state.packets[-1]
        for older in state.packets[:-1]:
            gap = newer.observation.captured_at-older.observation.captured_at
            if gap <= 1e-12:
                continue
            lower = (np.linalg.norm(newer.observation.position-older.observation.position)
                     - relative_error_radius(older, newer, shared_map))
            if lower > state.speed_bound*gap+1e-10:
                return False, 'observed_speed_bound_inconsistent'
    balls = state.velocity_balls
    for i, one in enumerate(balls):
        if np.linalg.norm(one.center) > one.radius+state.speed_bound+1e-10:
            return False, 'observed_velocity_speed_inconsistent'
        for two in balls[:i]:
            if np.linalg.norm(one.center-two.center) > one.radius+two.radius+1e-10:
                return False, 'observed_velocity_support_inconsistent'
    return True, 'observed_support_consistent_not_future_guarantee'
