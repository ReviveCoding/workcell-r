"""Run paired full-episode actuator-qualification studies on disjoint synthetic rosters."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import gzip
import json
import os
from pathlib import Path
import time
from unittest.mock import patch

for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "src"))

from workcell_r_v12 import controller, feasibility_v12 as formal
from workcell_r_v12.actuator_episode import make_fixture_arm

from actuator_study_protocol import (
    THREADS, STUDY, DOMAINS, POLICIES, INVALID_ARMS, PERFORMANCE_ARMS, NAMESPACE, ROSTER_SIZE,
    baseline_snapshot, digest, json_text, read_json, require_lock, roster_record, sha256,
    source_manifest, verify_disjointness, write_json,
)


def percentile_fields(samples: list[float]) -> dict:
    if not samples:
        return {
            "controller_p50_ms": 0.0,
            "controller_p95_ms": 0.0,
            "controller_p99_ms": 0.0,
            "controller_over_20ms": 0,
        }
    values = np.asarray(samples, dtype=float) * 1000.0
    return {
        "controller_p50_ms": float(np.percentile(values, 50)),
        "controller_p95_ms": float(np.percentile(values, 95)),
        "controller_p99_ms": float(np.percentile(values, 99)),
        "controller_over_20ms": int(np.sum(values > 20.0)),
    }


def behavior_payload(result: dict) -> tuple[str, dict[str, np.ndarray]]:
    ignored = {
        "actuator_audit",
        "robot_trajectory",
        "raw_compute_times_s",
        "compute_times_s",
        "compute_seconds_sum",
        "measured_over_budget_events",
        "planning_stage_seconds",
    }
    body = {key: value for key, value in result.items() if key not in ignored}

    # Compare every physical audit event, including capture, epochs, plan, catalog,
    # breach markers and permit deadlines. Only evidence inputs / audit identifiers vary.
    identity = {"command", "evidence", "status", "attestation_digest", "issued_status",
                "issued_evidence_digest"}
    body["events"] = []
    for event in result["actuator_audit"]["events"]:
        physical = {k: v for k, v in event.items() if k not in identity}
        for key in ("issued_for", "prior_permit_command"):
            if key in physical:
                physical[key] = physical[key].rsplit("/", 2)[-2:]
        body["events"].append(physical)

    def native(value):
        if isinstance(value, np.ndarray):
            return value.tolist()
        if isinstance(value, np.generic):
            return value.item()
        raise TypeError(type(value).__name__)

    text = json.dumps(body, sort_keys=True, default=native, allow_nan=False)
    trajectory = {key: np.asarray(value) for key, value in vars(result["robot_trajectory"]).items()}
    return text, trajectory


def equal_behavior(reference: dict, candidate: dict) -> tuple[bool, str]:
    left, left_traj = behavior_payload(reference)
    right, right_traj = behavior_payload(candidate)
    if left != right or left_traj.keys() != right_traj.keys():
        return False, "result_payload"
    for key in left_traj:
        if not np.array_equal(left_traj[key], right_traj[key]):
            return False, f"trajectory:{key}"
    return True, ""


def rollout(episode, policy: str, expanded: bool, arm: str):
    config = formal.config(episode.domain, expanded)
    adapter = make_fixture_arm(arm)
    return controller.evaluate_episode(
        episode,
        0,
        config,
        "joint_schedule_retry",
        start_override=float(episode.query_starts[0]) + 0.02,
        observations_override=formal.obs_global(episode, 0),
        actuator_episode=adapter,
    )


def first_rejected_stage(result: dict) -> str | None:
    for item in result.get("trace", ()):
        if item.get("stage") in ("start", "monitor") and not item.get("allowed", False):
            return str(item["stage"])
    return None


def phase_progress(episode, result: dict) -> tuple[bool, bool, bool]:
    robot = result["robot_trajectory"]
    deadline = result["deadline"]
    at_work = (np.max(np.abs(robot.positions), axis=1) <= 1e-9) & (
        np.max(np.abs(robot.velocities), axis=1) <= 1e-9)
    reached = bool(np.any(at_work & (robot.knots <= deadline + 1e-10)))
    held = 0.
    dwell = False
    for i, duration in enumerate(np.diff(np.minimum(robot.knots, deadline))):
        stationary = at_work[i] and np.max(np.abs(robot.accelerations[i])) <= 1e-9
        held = held + duration if stationary else 0.
        dwell |= held >= episode.dwell - 1e-10
    returns = [a["returned_home_at"] if a["returned_home_at"] is not None else a["planned_end_at"]
               for a in result["attempt_records"] if a["returned_home_at"] is not None
               or a["end_reason"] == "completed"]
    return reached, bool(dwell), any(t <= deadline + 1e-10 for t in returns)


def summarize(episode, roster: str, policy: str, arm: str, result: dict) -> dict:
    events = result["actuator_audit"]["events"]
    status_counts = Counter(event["status"] for event in events)
    catalog_counts = Counter(event["catalog_source"] for event in events)
    stage_counts = Counter(event["stage"] for event in events)
    permit_events = [event for event in events if event["stage"] == "permit"]
    fallback_events = [
        event
        for event in events
        if arm != "GLOBAL" and event["catalog_source"] == "global"
    ]
    actual_breach_events = [
        event for event in events if "actuator_outside_catalog" in event.get("actual_breaches", ())
    ]
    work_arrival, dwell_complete, home_return = phase_progress(episode, result)
    minimum_margin = result.get("minimum_margin")
    penetration = None if minimum_margin is None else max(0.0, -float(minimum_margin))
    row = {
        "roster": roster,
        "parent": str(episode.seed),
        "seed": str(episode.seed),
        "domain": episode.domain,
        "case": episode.case,
        "policy": policy,
        "arm": arm,
        "outcome": result["outcome"],
        "started": bool(result["started"]),
        "completed": result["outcome"] == "completed",
        "failed": result["outcome"] == "failed",
        "safe_abort": result["outcome"] == "safe_abort",
        "deferred": result["outcome"] == "deferred",
        "work_arrival": work_arrival,
        "dwell_complete": dwell_complete,
        "home_return": home_return,
        "first_attempt_completion": result["outcome"] == "completed" and int(result["attempts"]) == 1,
        "retry_completion": result["outcome"] == "completed" and int(result["attempts"]) > 1,
        "attempts": int(result["attempts"]),
        "retries": int(result["retries"]),
        "actual_reapproaches": int(result.get("actual_reapproaches", 0)),
        "observations_used": int(result["observations_used"]),
        "guard_checks": int(result["guard_checks"]),
        "monitor_checks": int(result["monitor_checks"]),
        "first_abort_reason": result.get("first_abort_reason"),
        "first_abort_stage": first_rejected_stage(result),
        "first_abort_at": result.get("first_abort_at"),
        "first_abort_applied_at": result.get("first_abort_applied_at"),
        "abort_at": result.get("abort_at"),
        "applied_at": result.get("applied_at"),
        "returned_home_at": max((a["returned_home_at"] if a["returned_home_at"] is not None
                                 else a["planned_end_at"] for a in result["attempt_records"]
                                 if a["returned_home_at"] is not None or a["end_reason"] == "completed"), default=None),
        "actual_start": result.get("actual_start"),
        "task_end": result.get("task_end"),
        "first_warning": result.get("first_warning"),
        "first_violation": result.get("first_violation"),
        "warning_lead_s": result.get("warning_lead_s"),
        "minimum_margin": minimum_margin,
        "minimum_at": result.get("minimum_at"),
        "penetration_m": penetration,
        "qualification_status_counts": json_text(dict(status_counts)),
        "catalog_source_counts": json_text(dict(catalog_counts)),
        "stage_counts": json_text(dict(stage_counts)),
        "qualified_decisions": int(catalog_counts.get("authorized_boundary", 0)),
        "global_decisions": int(catalog_counts.get("global", 0)),
        "permit_issues": len(permit_events),
        "permit_revalidations": sum(bool(event.get("allowed")) for event in permit_events),
        "permit_invalidations": sum(not bool(event.get("allowed")) for event in permit_events),
        "permit_reuse": 0,
        "fallback_count": len(fallback_events),
        "fallback_reasons": json_text(dict(Counter(event["status"] for event in fallback_events))),
        "actual_actuator_breach_events": len(actual_breach_events),
        "breached_permits": sum(
            bool(event.get("allowed")) and "actuator_outside_catalog" in event.get("actual_breaches", ())
            for event in permit_events
        ),
        "controller_samples_s": json_text(result["raw_compute_times_s"]),
        "failed_started": bool(result["started"] and result["outcome"] == "failed"),
        "actual_control_delay_s": float(result["actual_control_delay_s"]),
        "actual_retreat_amax": float(result["actual_retreat_amax"]),
    }
    row.update(percentile_fields(list(result.get("raw_compute_times_s", ()))))
    return row


def physical_digest(result):
    body, trajectory = behavior_payload(result)
    h = hashlib.sha256(body.encode())
    for key, array in sorted(trajectory.items()):
        h.update(json_text([key, array.shape, array.dtype.str]).encode())
        h.update(array.tobytes())
    return h.hexdigest()


def run_parent(task, roster, output):
    episode = formal.generate_episode(int(task["seed"]), task["domain"], with_labels=False)
    if episode.case != task["case"] or episode.domain != task["domain"] or str(episode.seed) != task["seed"]:
        raise ValueError("Episode identity differs from roster")
    rows = []
    path = output / "audit" / (task["seed"] + ".jsonl.gz")
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=1) as handle:
        def evaluate(policy, expanded, arm):
            result = rollout(episode, policy, expanded, arm)
            handle.write(json_text(dict(policy=policy, arm=arm, audit=result["actuator_audit"],
                                        attempts=result["attempt_records"])) + "\n")
            return result

        for policy, expanded in POLICIES:
            if roster != "equivalence":
                for arm in PERFORMANCE_ARMS:
                    rows.append(summarize(episode, roster, policy, arm, evaluate(policy, expanded, arm)))
                continue
            with patch.object(controller, "perf_counter", lambda: 0.0):
                reference = evaluate(policy, expanded, "GLOBAL")
                reference_digest = physical_digest(reference)
                for arm in INVALID_ARMS:
                    candidate = evaluate(policy, expanded, arm)
                    equal, mismatch = equal_behavior(reference, candidate)
                    events = candidate["actuator_audit"]["events"]
                    fallback = sum(e["catalog_source"] == "global" and e["models"] == formal.CATALOG
                                   for e in events)
                    rows.append(dict(roster=roster, parent=task["seed"], seed=task["seed"],
                                     domain=episode.domain, case=episode.case, policy=policy, arm=arm,
                                     behavior_equal=equal, mismatch=mismatch, events=len(events),
                                     fallback_events=fallback, global_digest=reference_digest,
                                     candidate_digest=physical_digest(candidate),
                                     status_counts=json_text(dict(Counter(e["status"] for e in events)))))
    return rows, (path.name, sha256(path))


def run_registered(roster, output, workers=8):
    if output.exists():
        raise FileExistsError(output)
    manifest = source_manifest(running=True)
    lock = digest(manifest)
    baseline = baseline_snapshot()
    if baseline != read_json(output.parent / "baseline-before.json"):
        raise ValueError("Frozen baseline differs from pre-study snapshot")
    if roster != "smoke":
        from verify_actuator_full_episode import verify_phase, confirmation_gate
        previous = list(ROSTER_SIZE)[list(ROSTER_SIZE).index(roster) - 1]
        verify_phase(output.parent / previous)
        if roster == "confirmation" and not confirmation_gate(output.parent)["confirmation_required"]:
            raise ValueError("Confirmation gate closed")
    disjoint = verify_disjointness()
    record = roster_record(roster, manifest)
    output.mkdir(parents=True, exist_ok=False)
    (output / "audit").mkdir()
    write_json(output / "roster.json", record)
    write_json(output / "manifest.json", manifest)
    write_json(output / "baseline-before.json", baseline)
    start = time.monotonic()
    rows, audits = [], {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_parent, task, roster, output) for task in record["parents"]]
        for done, future in enumerate(as_completed(futures), 1):
            batch, (name, audit_hash) = future.result()
            audits[name] = audit_hash
            rows.extend(batch)
            if done % 20 == 0 or done == len(futures):
                print(f"{roster} {done}/{len(futures)} parents", flush=True)
    for row in rows:
        row.update(namespace=NAMESPACE[roster], source_manifest_sha256=lock,
                   benchmark_sha256=record["benchmark_sha256"])
    rows.sort(key=lambda row: (row["domain"], row["parent"], row["policy"], row["arm"]))
    pd.DataFrame(rows).to_csv(output / "rows.csv", index=False, lineterminator="\n")
    require_lock(manifest, source_manifest(running=True))
    if baseline != baseline_snapshot():
        raise ValueError("Frozen baseline changed during roster")
    write_json(output / "audit-hashes.json", audits)
    runtime = dict(roster=roster, workers=workers, seconds=time.monotonic()-start, parents=len(futures),
                   rows=len(rows), rows_sha256=sha256(output / "rows.csv"), roster_sha256=record["roster_sha256"],
                   source_manifest_sha256=lock, source_after_sha256=lock, benchmark_sha256=record["benchmark_sha256"],
                   baseline_sha256=digest(baseline), audit_inventory_sha256=digest(audits),
                   seed_audit=disjoint, threads={name: os.environ[name] for name in THREADS})
    write_json(output / "runtime.json", runtime)
    print(json_text(runtime), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roster", choices=tuple(ROSTER_SIZE), required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    run_registered(args.roster, args.output or STUDY / args.roster, args.workers)


if __name__ == "__main__":
    main()
