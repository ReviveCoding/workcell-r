"""Replay frozen G2 decisions and capture the inputs of actual rejected guards."""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import json
import math
from pathlib import Path

from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.controller import evaluate_episode
from workcell_r_v12.supervisor import plan_hash

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "baselines/v0.12_g2_extended/results/g2_feasibility_formal/feasibility_rows.csv"
POLICIES = ("F0_global_reference", "FEXP_expanded_library")


def known_parents():
    parents = {}
    with FROZEN.open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["domain"] not in ("nominal", "joint_shift"):
                continue
            key = (row["domain"], int(row["parent"]))
            pair = parents.setdefault(key, {})
            if row["policy"] in pair:
                raise ValueError(f"Duplicate policy row for {key}")
            pair[row["policy"]] = row
    if len(parents) != 400 or any(set(pair) != set(POLICIES) for pair in parents.values()):
        raise ValueError("Incomplete known parent roster")
    return parents


def check_frozen(row, episode, result):
    observed = dict(case=episode.case, outcome=result["outcome"], started=result["started"],
                    completed=result["outcome"] == "completed", failed=result["outcome"] == "failed",
                    min_clearance=result["minimum_margin"], selected_speed=result["planned_speed"],
                    departure_plan_retentions=result["retained_departure_decisions"])
    for key in ("observations_used", "guard_checks", "attempts", "actual_reapproaches",
                "departure_plan_revisions"):
        observed[key] = result[key]
    differences = {}
    for key, value in observed.items():
        if key in ("min_clearance", "selected_speed"):
            equal = math.isclose(float(row[key]), value, rel_tol=0, abs_tol=1e-10)
        else:
            equal = str(value) == row[key]
        if not equal:
            differences[key] = [row[key], value]
    return differences


class FirstRejections:
    """Observe actual guards only. Store references, defer analysis until rollout ends."""

    def __init__(self):
        self.seen = set()
        self.events = []

    def __call__(self, stage, plan, now, state, answer):
        roles = []
        if answer["reason"] == "clearance_bound":
            roles.append("first_clearance")
            if stage == "monitor":
                roles.append("first_monitor_clearance")
        if stage == "monitor":
            roles.append("first_monitor_reject")
        new_roles = [role for role in roles if role not in self.seen]
        if new_roles:
            self.seen.update(new_roles)
            self.events.append((new_roles, stage, plan, now, state, answer))

    def records(self):
        for roles, stage, plan, now, state, answer in self.events:
            packets = []
            for packet in state.packets:
                obs = asdict(packet.observation)
                obs["position"] = obs["position"].tolist()
                packets.append(dict(observation=obs, map_version=packet.map_version,
                                    map_influence=packet.map_influence.tolist(),
                                    residual_radius=packet.residual_radius))
            yield dict(roles=roles, stage=stage, at=now, packets=packets,
                       plan_hash=plan_hash(plan), plan={name: getattr(plan, name).tolist()
                       for name in ("knots", "positions", "velocities", "accelerations")},
                       decision=answer, state_valid=state.valid, state_reason=state.reason)


def replay_parent(item):
    (domain, parent), pair = item
    episode = generate_episode(parent, domain, with_labels=False)
    records = []
    for policy in POLICIES:
        cfg = formal.config(domain, expanded=policy == POLICIES[1])
        collector = FirstRejections()
        result = evaluate_episode(episode, 0, cfg, "joint_schedule_retry",
                                  start_override=float(episode.query_starts[0]) + cfg.planning_budget_s,
                                  observations_override=formal.obs_global(episode),
                                  rejection_observer=collector)
        records.append(dict(parent=parent, domain=domain, policy=policy,
                            differences=check_frozen(pair[policy], episode, result),
                            outcome=result["outcome"], started=result["started"],
                            observations_used=result["observations_used"], guard_checks=result["guard_checks"],
                            compute_times_s=result["compute_times_s"], first_abort_at=result["first_abort_at"],
                            first_abort_applied_at=result["first_abort_applied_at"],
                            first_abort_reason=result["first_abort_reason"], events=list(collector.records())))
    return records


def capture(output, workers):
    parents = known_parents()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream, ProcessPoolExecutor(workers) as pool:
        for i, records in enumerate(pool.map(replay_parent, parents.items()), 1):
            for record in records:
                stream.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")
            stream.flush()
            if i % 20 == 0 or i == 1:
                print(f"Captured {i}/{len(parents)} independent parents", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    capture(args.output, args.workers)
