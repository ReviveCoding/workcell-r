"""Paired, offline guard diagnostics for the frozen G2 known-parent replay."""
from __future__ import annotations

from dataclasses import replace
import math

import numpy as np

from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v08.runtime import Observation
from workcell_r_v10.state_bounds import Packet, synthetic_packet
from . import feasibility_v12 as formal
from .controller import guard_candidate
from .state_bounds import build_state, observed_motion_consistency, tighten_state
from .supervisor import plan_hash


# Each single-factor comparison uses the same unmodified reference. Joint arms
# are evaluated directly because their marginal effects need not be additive.
VARIANTS = {
    "global": (),
    "motion": ("motion",),
    "actuator": ("actuator",),
    "timing": ("timing",),
    "sensor": ("sensor",),
    "geometry": ("geometry",),
    "map": ("map",),
    "MA": ("motion", "actuator"),
    "MA-T": ("motion", "actuator", "timing"),
    "MAST": ("motion", "actuator", "sensor", "timing"),
}


def variant_config(cfg, factors):
    if "motion" in factors:
        cfg = replace(cfg, obstacle_speed_bound=2.5, obstacle_acceleration_bound=8.)
    if "actuator" in factors:
        cfg = replace(cfg, actuator_models=((.04, 8.),))
    if "timing" in factors:
        cfg = replace(cfg, planning_budget_s=.005, interval_s=.05)
    return cfg


def retained_packets(event):
    packets = []
    for item in event["packets"]:
        packet = synthetic_packet(Observation(**item["observation"]))
        if (packet.observation.available_at > event["at"] + 1e-12 or
                packet.map_version != item["map_version"] or
                not np.array_equal(packet.map_influence, item["map_influence"]) or
                not math.isclose(packet.residual_radius, item["residual_radius"], abs_tol=1e-12)):
            raise ValueError("Capture chronology or synthetic packet provenance mismatch")
        packets.append(packet)
    return packets


def shadow_state(packets, now, cfg, factors):
    # Seeding the builder's packet cache lets the normal estimator recompute all
    # velocity supports from the same captures with the declared map sensitivity.
    cache = {}
    observations = []
    for packet in packets:
        obs = packet.observation
        residual = packet.residual_radius
        influence = packet.map_influence
        map_radius = obs.error_radius - residual
        if "map" in factors:
            influence = np.zeros_like(influence)
            map_radius = 0.
        if "sensor" in factors:
            residual -= formal.SENSOR_INFLATION / 2
        if "sensor" in factors or "map" in factors:
            obs = replace(obs, error_radius=map_radius + residual)
            packet = Packet(obs, packet.map_version, influence, residual)
        observations.append(obs)
        cache[id(obs)] = packet
    state = build_state(observations, now, speed_bound=cfg.obstacle_speed_bound,
                        acceleration_bound=cfg.obstacle_acceleration_bound,
                        slab_bound=cfg.obstacle_z_bound, joint=True, shared_map=cfg.shared_map,
                        max_history=cfg.max_history, _packet_cache=cache)
    if state.valid and now - state.latest.captured_at > cfg.max_capture_age_s + 1e-12:
        return replace(state, valid=False, reason="latest_stale")
    if state.valid:
        valid, reason = observed_motion_consistency(state, cfg.shared_map)
        if not valid:
            return replace(state, valid=False, reason=reason)
    blocking = cfg.radius + cfg.required_margin + (cfg.backup_speed + cfg.obstacle_speed_bound)*cfg.coarse_step_s/2
    stronger = "geometry" in factors
    return tighten_state(state, blocking_distance=blocking, max_sweeps=12 if stronger else 4,
                         max_refined_points=128 if stronger else 32)


def compare_event(event, cfg):
    """Recheck a clearance rejection and return full-catalog paired margins."""
    now = event["at"]
    plan = PiecewiseTrajectory(**event["plan"])
    if plan_hash(plan) != event["plan_hash"]:
        raise ValueError("Candidate hash mismatch")
    packets = retained_packets(event)
    original = event["decision"]
    if original["reason"] != "clearance_bound":
        return []
    variants = []
    for name, factors in VARIANTS.items():
        alt = variant_config(cfg, factors)
        state = shadow_state(packets, now, alt, factors)
        if name == "global":
            replay = guard_candidate(plan, now, state, cfg)
            if replay != original:
                raise ValueError("Reconstructed guard differs from the original decision")
        # The original uses catalog-order early exit. Compare minima over all
        # models; retain individual failures even when a model has no bound.
        models = []
        for delay, decel in alt.actuator_models:
            single = replace(alt, actuator_models=((delay, decel),))
            result = guard_candidate(plan, now, state, single)
            margin = result["lower_margin"]
            if margin is not None and not math.isfinite(margin):
                margin = None
            models.append(dict(delay_s=delay, deceleration_mps2=decel, margin_m=margin,
                               reason=result["reason"], allowed=bool(result["allowed"])))
        values = [m["margin_m"] for m in models]
        margin = min(values) if all(v is not None for v in values) else None
        if name == "global":
            reference = margin
        variants.append(dict(variant=name, allowed=all(m["allowed"] for m in models),
                             margin_m=margin, delta_m=None if margin is None or reference is None
                             else margin-reference, models=models))
    return variants
