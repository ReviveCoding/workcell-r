"""v10 state evidence preserved; optional same-support v11 geometry refinement."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
import numpy as np
from workcell_r_v10.state_bounds import (EDGE_BOUNDS, OLD_INFLUENCE, REVISED_INFLUENCE,
    Packet, VelocityBall, StateBounds, StateBuilder, build_state,
    synthetic_packet, relative_error_radius, observed_motion_consistency)
from .geometry import refine_distance_lower, feasible_witness, proved_empty_support


@dataclass(frozen=True)
class TightenedStateBounds(StateBounds):
    blocking_distance: float = .55
    max_sweeps: int = 4
    max_refined_points: int = 32
    geometry_counts: dict = field(default_factory=dict, compare=False)

    def distance_lower(self, robot_positions, future_times):
        centers, radii = self.centers_radii(future_times)
        answer, stats = refine_distance_lower(robot_positions, centers, radii,
            self.slab_bound, blocking_distance=self.blocking_distance,
            max_sweeps=self.max_sweeps, max_points=self.max_refined_points)
        for key in ('points','verified_support_points','unverified_support_points',
                    'proved_empty_support_points','untouched_support_points','refined_points','improved_points'):
            self.geometry_counts[key] = self.geometry_counts.get(key, 0) + stats[key]
        self.geometry_counts['calls'] = self.geometry_counts.get('calls', 0) + 1
        self.geometry_counts['maximum_improvement'] = max(
            self.geometry_counts.get('maximum_improvement', 0.), stats['maximum_improvement'])
        return answer


def tighten_state(state, *, blocking_distance=.55, max_sweeps=4,
                  max_refined_points=32):
    """Keep all sensor/motion support and reject proved empty intersections.

    A strict feasible witness is a sufficient check, not a test complete for
    all nonempty intersections. Very thin or difficult intersections retain
    the old distance bound and receive no dual improvement. No statistical or
    learned support is substituted. Incomplete emptiness detection does not
    itself establish physical validity of the inherited declared support.
    """
    if not np.isfinite(blocking_distance) or blocking_distance < 0:
        raise ValueError('Finite nonnegative refinement threshold required')
    values = {f.name:getattr(state, f.name) for f in fields(StateBounds)}
    if state.valid:
        c, r = state.centers_radii([state.now])
        if bool(proved_empty_support(c,r,state.slab_bound)[0]):
            values.update(valid=False, reason='support_proved_empty')
    return TightenedStateBounds(**values, blocking_distance=float(blocking_distance),
        max_sweeps=int(max_sweeps), max_refined_points=int(max_refined_points))


def obstacle_speed_upper(state, future_times):
    """Conservative speed-norm upper bound under the declared global envelope.

    Every VelocityBall bounds true velocity at its reference time.  Bounded
    acceleration propagates that ball to the requested future time.  The
    intersection can use the minimum of all valid upper bounds without
    narrowing the declared global speed support.
    """
    times=np.atleast_1d(np.asarray(future_times,float))
    if np.any(times < state.now-1e-10):
        raise ValueError('Speed bounds are only for now and future times')
    upper=np.full(len(times),float(state.speed_bound))
    for vb in state.velocity_balls:
        dt=np.abs(times-float(vb.at))
        candidate=np.linalg.norm(vb.center)+float(vb.radius)+float(state.acceleration_bound)*dt
        upper=np.minimum(upper,candidate)
    return np.minimum(upper,float(state.speed_bound))
