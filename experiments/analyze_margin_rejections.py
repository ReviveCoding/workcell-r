"""Evaluate same-candidate counterfactual margins after the policy replay has finished."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path

from capture_margin_rejections import POLICIES, known_parents
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.margin_attribution import compare_event

COLUMNS = ("parent", "domain", "policy", "outcome", "roles", "stage", "reject_at_s",
           "original_reason", "original_margin_m", "original_catalog_evaluated",
           "plan_hash", "variant", "allowed", "margin_m", "delta_m", "models")


def analyze(record):
    cfg = formal.config(record["domain"], expanded=record["policy"] == POLICIES[1])
    for event in record["events"]:
        actual = event["decision"]
        for result in compare_event(event, cfg):
            yield dict(parent=record["parent"], domain=record["domain"], policy=record["policy"],
                       outcome=record["outcome"], roles="|".join(event["roles"]), stage=event["stage"],
                       reject_at_s=event["at"], original_reason=actual["reason"],
                       original_margin_m=actual["lower_margin"],
                       original_catalog_evaluated=actual["catalog_evaluated"],
                       plan_hash=event["plan_hash"], variant=result["variant"],
                       allowed=result["allowed"], margin_m=result["margin_m"],
                       delta_m=result["delta_m"], models=json.dumps(result["models"], allow_nan=False))


def analyze_record(record):
    return list(analyze(record))


def read_verified_replay(path):
    roster = known_parents()
    expected = {(domain, parent, policy) for domain, parent in roster for policy in POLICIES}
    with path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream]
    keys = {(r["domain"], r["parent"], r["policy"]) for r in records}
    if len(records) != len(expected) or keys != expected:
        raise ValueError("Frozen roster mismatch or duplicate replay rows")
    for record in records:
        key = (record["domain"], record["parent"])
        frozen = roster[key][record["policy"]]
        if (record["differences"] or frozen["outcome"] != record["outcome"] or
                (frozen["started"] == "True") != record["started"] or
                int(frozen["guard_checks"]) != record["guard_checks"] or
                int(frozen["observations_used"]) != record["observations_used"] or
                len(record["compute_times_s"]) != record["guard_checks"]):
            raise ValueError(f"Frozen replay differs at {key} {record['policy']}")
        rejects = [e for e in record["events"] if "first_monitor_reject" in e["roles"]]
        if record["first_abort_at"] is not None:
            if (len(rejects) != 1 or rejects[0]["decision"]["reason"] != record["first_abort_reason"] or
                    abs(rejects[0]["at"] + .02 - record["first_abort_at"]) > 1e-10):
                raise ValueError(f"First monitor rejection differs from abort record at {key}")
    return records


def run(replay, output, workers):
    records = read_verified_replay(replay)
    with output.open("x", encoding="utf-8", newline="") as stream, ProcessPoolExecutor(workers) as pool:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for i, rows in enumerate(pool.map(analyze_record, records), 1):
            writer.writerows(rows)
            if i % 100 == 0:
                stream.flush()
                print(f"Compared {i}/{len(records)} policy rows", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    run(args.replay, args.output, args.workers)
