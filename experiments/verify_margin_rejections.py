"""Create or recheck a portable receipt for a completed margin-attribution run."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from analyze_margin_rejections import read_verified_replay
from capture_margin_rejections import FROZEN, POLICIES, ROOT
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.margin_attribution import VARIANTS, variant_config


def digest(path, normalize=False):
    data = path.read_bytes()
    if normalize:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def number(value):
    return None if value == "" else float(value)


def close(a, b):
    if a is None or b is None:
        return a is b
    return math.isfinite(a) and math.isclose(a, b, rel_tol=0, abs_tol=1e-12)


def verify_rows(path, records):
    events = {}
    for r in records:
        for e in r["events"]:
            if e["decision"]["reason"] == "clearance_bound":
                key = (r["domain"], r["parent"], r["policy"], "|".join(e["roles"]))
                if key in events:
                    raise ValueError(f"Duplicate event {key}")
                events[key] = (r, e)
    groups = defaultdict(dict)
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = (row["domain"], int(row["parent"]), row["policy"], row["roles"])
            record, event = events[key]
            name = row["variant"]
            if name in groups[key]:
                raise ValueError(f"Duplicate comparison {key} {name}")
            actual = event["decision"]
            if (row["plan_hash"] != event["plan_hash"] or row["stage"] != event["stage"] or
                    not close(float(row["reject_at_s"]), event["at"]) or row["outcome"] != record["outcome"] or
                    row["original_reason"] != actual["reason"] or actual["allowed"] or
                    int(row["original_catalog_evaluated"]) != actual["catalog_evaluated"] or
                    not close(number(row["original_margin_m"]), actual["lower_margin"])):
                raise ValueError(f"Pairing or original decision differs at {key}")
            cfg = variant_config(formal.config(key[0], key[2] == POLICIES[1]), VARIANTS[name])
            models = json.loads(row["models"])
            if tuple((m["delay_s"], m["deceleration_mps2"]) for m in models) != cfg.actuator_models:
                raise ValueError(f"Actuator catalog mismatch at {key} {name}")
            allowed = all(m["allowed"] for m in models)
            margins = [m["margin_m"] for m in models]
            margin = min(margins) if None not in margins else None
            if (any(m["allowed"] != (m["reason"] == "approved") or
                    m["allowed"] != (m["margin_m"] is not None and m["margin_m"] >= cfg.required_margin)
                    for m in models) or row["allowed"] != str(allowed) or
                    not close(number(row["margin_m"]), margin)):
                raise ValueError(f"Model or catalog decision differs at {key} {name}")
            if name == "global":
                for original, checked in zip(actual["actuator_bounds"], models):
                    if not close(original["lower_margin"], checked["margin_m"]):
                        raise ValueError(f"Original per-model margin mismatch at {key}")
            groups[key][name] = (margin, number(row["delta_m"]), allowed)
    if groups.keys() != events.keys():
        raise ValueError("Missing or extra clearance events")
    stats = defaultdict(list)
    for key, group in groups.items():
        if group.keys() != VARIANTS.keys() or group["global"][2]:
            raise ValueError(f"Missing comparison or unexpected original approval at {key}")
        base = group["global"][0]
        for name, (margin, delta, allowed) in group.items():
            if not close(delta, None if base is None or margin is None else margin-base):
                raise ValueError(f"Unpaired margin difference at {key} {name}")
            if "first_monitor_clearance" in key[3].split("|"):
                stats[key[2], name].append((delta, allowed))
    return stats


def summarize(records, stats):
    result = {}
    for policy in POLICIES:
        rows = [r for r in records if r["policy"] == policy]
        times = np.array([t for r in rows for t in r["compute_times_s"]])
        by_outcome = Counter(r["outcome"] for r in rows)
        started = sum(r["started"] for r in rows)
        summary = dict(independent_parents=len(rows), started=started,
                       **{outcome: by_outcome[outcome] for outcome in ("completed", "failed", "safe_abort", "deferred")},
                       completion_rate=by_outcome["completed"]/len(rows), failure_rate=by_outcome["failed"]/len(rows),
                       started_failure_rate=by_outcome["failed"]/started if started else None,
                       observations=sum(r["observations_used"] for r in rows),
                       guards=sum(r["guard_checks"] for r in rows),
                       controller_decision_ms=dict(zip(("p50", "p95", "p99"), np.percentile(times*1000, [50, 95, 99]))),
                       measured_over_20ms=int((times > .02).sum()), enforced_watchdog_misses=0,
                       first_abort_reasons=dict(Counter(r["first_abort_reason"] for r in rows)),
                       first_monitor_clearance={})
        for name in VARIANTS:
            pairs = stats[policy, name]
            differences = [delta for delta, _ in pairs if delta is not None]
            summary["first_monitor_clearance"][name] = dict(
                events=len(pairs), allowed=sum(allowed for _, allowed in pairs), finite_pairs=len(differences),
                median_delta_mm=float(np.median(differences)*1000) if differences else None)
        result[policy] = summary
    return result


def receipt(replay, margins):
    frozen_hash = digest(FROZEN, normalize=True)
    frozen_receipt = FROZEN.parents[2] / "verification/portable_result_verification.json"
    frozen_rel = FROZEN.relative_to(FROZEN.parents[2]).as_posix()
    expected_hash = next(r["sha256"] for r in json.loads(frozen_receipt.read_text())["files"]
                         if r["path"] == frozen_rel)
    if frozen_hash != expected_hash:
        raise ValueError("Frozen formal result hash mismatch")
    records = read_verified_replay(replay)
    stats = verify_rows(margins, records)
    return dict(status="PASS", diagnostic_id="v0.12-g2-known-margin-attribution-v1",
                source_benchmark="v0.12-g2-global", evidence="development_paired_counterfactual",
                independent_parents=len({r["parent"] for r in records}), policy_rows=len(records),
                benchmark_config=json.loads((ROOT/"configs/frozen_v12_global_g2.json").read_text()),
                full_additional_sensor_inflation_m=formal.SENSOR_INFLATION,
                timing=dict(planning_s=.02, monitor_s=.1, mode="conditional_reserved_compute_model",
                            measured_scope="instrumented replay wall time; see run report for host and worker count",
                            selector="not executed"),
                frozen_rows_lf_sha256=frozen_hash, replay_sha256=digest(replay), margins_sha256=digest(margins),
                results=summarize(records, stats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("replay", "margins", "receipt"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--write", action="store_true", help="write a new receipt without overwriting")
    args = parser.parse_args()
    actual = receipt(args.replay, args.margins)
    if args.write:
        with args.receipt.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(actual, stream, indent=2, allow_nan=False)
            stream.write("\n")
    elif actual != json.loads(args.receipt.read_text(encoding="utf-8")):
        raise SystemExit("Receipt mismatch")
    print(f"PASS: {actual['independent_parents']} parents, {actual['policy_rows']} policy replays")
