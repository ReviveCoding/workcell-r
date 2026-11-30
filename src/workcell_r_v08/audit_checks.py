"""Independent arithmetic, continuous-geometry, and causal-log audit helpers.

These functions never select policies, fit models, or change frozen results.
The geometry evaluator reconstructs squared-distance polynomials separately
from physics.continuous_clearance. It is a numerical cross-check, not a
formal interval-arithmetic certificate.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from numpy.polynomial import Polynomial


def verify_preserved_baselines(workspace: str | Path) -> dict:
    root = Path(workspace)
    specs = [(root / "workcell_r_v07" / "MANIFEST.json", root, "files"),
             (root / "workcell_r_pilot" / "MANIFEST.json", root / "workcell_r_pilot",
              "files_excluding_this_manifest")]
    checks = []
    for manifest_path, base, key in specs:
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw)
        missing, mismatched = [], []
        for row in manifest[key]:
            path = base / row["path"]
            if not path.is_file():
                missing.append(row["path"])
                continue
            data = path.read_bytes()
            if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
                mismatched.append(row["path"])
        checks.append({"manifest": str(manifest_path.relative_to(root)),
                       "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                       "entries": len(manifest[key]), "missing": missing,
                       "mismatched": mismatched})
    return {"passed": all(not c["missing"] and not c["mismatched"] for c in checks),
            "checks": checks}


def independent_clearance(first, second, start: float, end: float, radius: float) -> dict:
    """Recompute segment extrema and first interior interval with Polynomial.

    Trajectories need only expose knots and state(t). Quartic roots partition
    contact intervals; derivative roots establish the global minimum. Boundary
    contact without interior penetration remains nonfailure.
    """
    if end <= start or radius < 0:
        raise ValueError("Invalid clearance audit interval or radius")
    knots = np.unique(np.r_[start, end,
                           first.knots[(first.knots > start) & (first.knots < end)],
                           second.knots[(second.knots > start) & (second.knots < end)]])
    best_squared, best_at, first_entry = float("inf"), None, None
    for lo, hi in zip(knots[:-1], knots[1:]):
        p1, v1, a1 = first.state(float(lo))
        p2, v2, a2 = second.state(float(lo))
        squared = Polynomial([0.])
        for axis in range(3):
            coordinate = Polynomial([p1[axis] - p2[axis], v1[axis] - v2[axis],
                                     .5 * (a1[axis] - a2[axis])])
            squared = squared + coordinate * coordinate
        duration = float(hi - lo)
        candidates = [0., duration]
        for root in squared.deriv().roots():
            if abs(complex(root).imag) <= 1e-8 and 0. < complex(root).real < duration:
                candidates.append(float(complex(root).real))
        values = squared(np.asarray(candidates))
        i = int(np.argmin(values))
        if float(values[i]) < best_squared:
            best_squared, best_at = float(values[i]), float(lo + candidates[i])
        if first_entry is None and np.min(values) < radius * radius:
            distance_boundary = squared - radius * radius
            boundaries = [0., duration]
            for root in distance_boundary.roots():
                if abs(complex(root).imag) <= 1e-7 and 0. < complex(root).real < duration:
                    boundaries.append(float(complex(root).real))
            boundaries = sorted(set(boundaries))
            for left, right in zip(boundaries[:-1], boundaries[1:]):
                if distance_boundary((left + right) / 2) < 0:
                    first_entry = float(lo + left)
                    break
    minimum = float(np.sqrt(max(0., best_squared))) - radius
    return {"minimum_margin": minimum, "minimum_at": best_at,
            "failed": bool(minimum < 0), "first_violation": first_entry,
            "continuous_segments": len(knots) - 1}


def audit_runtime_result(result: dict, obstacle, observations, config) -> dict:
    independent = independent_clearance(result["robot_trajectory"], obstacle,
                                        0., config.horizon, config.radius)
    minimum_difference = abs(independent["minimum_margin"] - result["minimum_margin"])
    if minimum_difference > 1e-8:
        raise AssertionError(f"Continuous minimum mismatch: {minimum_difference}")
    if independent["failed"] != result["failed"]:
        # Extremely near-contact floats require explicit reporting, not a
        # hidden tolerance that silently converts penetration into success.
        raise AssertionError("Independent continuous failure predicate mismatch")
    left, right = independent["first_violation"], result["first_violation"]
    if (left is None) != (right is None):
        raise AssertionError("First-violation existence mismatch")
    first_difference = 0. if left is None else abs(left - right)
    if first_difference > 1e-7:
        raise AssertionError(f"First-violation time mismatch: {first_difference}")
    by_id = {o.capture_id: o for o in observations}
    if len(by_id) != len(observations):
        raise AssertionError("Duplicate observation capture identifiers")
    for trace in result["trace"]:
        arrived = [o for o in observations if o.available_at <= trace["at"] + 1e-12]
        expected = max(arrived, key=lambda o: (o.captured_at, o.available_at, o.capture_id)) if arrived else None
        observed_id = trace["capture_id"]
        if observed_id != (None if expected is None else expected.capture_id):
            raise AssertionError("Guard did not use latest arrived observation")
        if observed_id is not None:
            obs = by_id[observed_id]
            if (obs.available_at > trace["at"] + 1e-12 or
                    obs.captured_at > obs.available_at or
                    obs.captured_at != trace["captured_at"] or
                    obs.available_at != trace["available_at"]):
                raise AssertionError("Guard observation chronology/provenance mismatch")
    used = {trace["capture_id"] for trace in result["trace"] if trace["capture_id"] is not None}
    if result["observations_used"] != len(used):
        raise AssertionError("Distinct processed-observation count mismatch")
    if "distinct_used_capture_ids" in result and set(result["distinct_used_capture_ids"]) != used:
        raise AssertionError("Distinct processed-observation identities mismatch")
    expected_outcome = ("failed" if result["failed"] else "deferred" if not result["started"]
                        else "safe_abort" if result["aborted"] else "completed")
    if result["outcome"] != expected_outcome:
        raise AssertionError("Outcome partition mismatch")
    if result["aborted"]:
        if (result["abort_at"] is None or result["applied_at"] is None or
                result["returned_home_at"] is None or
                result["applied_at"] < result["abort_at"] or
                result["returned_home_at"] < result["applied_at"]):
            raise AssertionError("Physical fallback chronology mismatch")
        delay = (config.control_delay_s if config.actual_control_delay_s is None
                 else config.actual_control_delay_s)
        acceleration_limit = (config.amax if config.actual_retreat_amax is None
                              else config.actual_retreat_amax)
        expected_application = min(config.horizon, result["abort_at"] + delay)
        if abs(result["applied_at"] - expected_application) > 1e-10:
            raise AssertionError("Fallback did not include actual actuator delay")
        robot = result["robot_trajectory"]
        tail = robot.knots[:-1] >= result["applied_at"] - 1e-10
        if np.any(np.linalg.norm(robot.accelerations[tail], axis=1) > acceleration_limit + 1e-8):
            raise AssertionError("Fallback exceeded actual acceleration limit")
        position, velocity, _ = robot.state(result["returned_home_at"])
        if np.linalg.norm(position - [0., 0., config.home_z]) > 1e-8 or np.linalg.norm(velocity) > 1e-8:
            raise AssertionError("Fallback did not physically stop at protected home")
    return {"passed": True, "minimum_absolute_error_m": minimum_difference,
            "first_violation_absolute_error_s": first_difference,
            "guard_events_checked": len(result["trace"]),
            "independent_continuous_segments": independent["continuous_segments"]}
