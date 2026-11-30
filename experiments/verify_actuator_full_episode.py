"""Verify a registered roster or independently rebuild the complete B2 receipt."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np
import pandas as pd

from actuator_study_protocol import (
    BENCHMARK, DOMAINS, INVALID_ARMS, PERFORMANCE_ARMS, POLICIES, ROOT, STUDY, THREADS,
    baseline_snapshot, digest, read_json, require_lock, roster_record, sha256, source_manifest,
    verify_disjointness, write_json,
)
from analyze_actuator_full_episode import analysis_record, tables

IDENTITY = set("roster namespace parent seed domain case policy arm source_manifest_sha256 benchmark_sha256".split())
PERFORMANCE = set("""
outcome started completed failed safe_abort deferred failed_started work_arrival dwell_complete home_return
first_attempt_completion retry_completion attempts retries actual_reapproaches observations_used guard_checks
monitor_checks first_abort_reason first_abort_stage first_abort_at first_abort_applied_at abort_at applied_at
returned_home_at actual_start task_end first_warning first_violation warning_lead_s minimum_margin minimum_at
penetration_m qualification_status_counts catalog_source_counts stage_counts qualified_decisions global_decisions
permit_issues permit_revalidations permit_invalidations permit_reuse fallback_count fallback_reasons
actual_actuator_breach_events breached_permits actual_control_delay_s actual_retreat_amax controller_samples_s
controller_p50_ms controller_p95_ms controller_p99_ms controller_over_20ms
""".split())
EQUIVALENCE = set("behavior_equal mismatch events fallback_events global_digest candidate_digest status_counts".split())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def check_axes(frame, roster):
    phase = roster["roster"]
    arms = INVALID_ARMS if phase == "equivalence" else PERFORMANCE_ARMS
    expected = {(p["seed"], p["domain"], p["case"], policy, arm)
                for p, (policy, _), arm in product(roster["parents"], POLICIES, arms)}
    keys = list(frame[["parent", "domain", "case", "policy", "arm"]].itertuples(index=False, name=None))
    check(len(keys) == len(expected) and set(keys) == expected, "Incomplete or duplicate registered pair")
    check((frame.parent == frame.seed).all(), "Seed mismatch")
    for name in ("roster", "namespace", "source_manifest_sha256", "benchmark_sha256"):
        check((frame[name] == roster[name]).all(), f"Row {name} mismatch")


def check_equivalence(frame):
    check(frame.behavior_equal.dtype == bool and frame.behavior_equal.all(), "Failed behavior equality")
    check(frame.mismatch.isna().all() and (frame.events > 0).all()
          and (frame.events == frame.fallback_events).all(), "Incomplete global fallback")
    check(frame.global_digest.str.fullmatch("[0-9a-f]{64}").all() and
          (frame.global_digest == frame.candidate_digest).all(), "Physical digest mismatch")
    check((frame.groupby(["parent", "policy"]).global_digest.nunique() == 1).all(), "Unpaired GLOBAL reference")
    for r in frame.itertuples():
        statuses = json.loads(r.status_counts)
        check(statuses == {r.arm.removeprefix("FAST_"): r.events},
              "Invalid arm obtained authority")


def check_performance(frame):
    outcomes = ["completed", "failed", "safe_abort", "deferred"]
    for k in outcomes + ["started", "failed_started", "first_attempt_completion", "retry_completion",
                         "dwell_complete", "work_arrival", "home_return"]:
        check(frame[k].dtype == bool, f"Invalid boolean {k}")
    for outcome in outcomes:
        check((frame[outcome] == (frame.outcome == outcome)).all(), "Outcome label mismatch")
    check((frame[outcomes].sum(axis=1) == 1).all(), "Terminal accounting")
    check((frame.started == (frame.attempts > 0)).all() and (frame.failed_started == (frame.failed & frame.started)).all()
          and (~frame.deferred | ~frame.started).all() and (~frame.safe_abort | frame.started).all(),
          "Started accounting")
    check((~frame.completed | (frame.started & frame.work_arrival & frame.dwell_complete & frame.home_return)).all(),
          "Incomplete task")
    check((frame.first_attempt_completion == (frame.completed & (frame.attempts == 1))).all() and
          (frame.retry_completion == (frame.completed & (frame.attempts > 1))).all(), "Attempt accounting")
    check(np.isfinite(frame.minimum_margin).all() and
          np.allclose(frame.penetration_m, np.maximum(0., -frame.minimum_margin)), "Clearance/penetration")
    for r in frame.itertuples():
        times = np.asarray(json.loads(r.controller_samples_s)) * 1000.
        check(len(times) == r.guard_checks and len(times) > 0 and np.isfinite(times).all() and (times >= 0).all(),
              "Controller timing sample count")
        check(np.allclose(np.percentile(times, [50,95,99]), [r.controller_p50_ms,r.controller_p95_ms,r.controller_p99_ms])
              and np.sum(times > 20.) == r.controller_over_20ms, "Controller timing statistics")
        statuses, cats, stages = (json.loads(v) for v in
                                  (r.qualification_status_counts, r.catalog_source_counts, r.stage_counts))
        check(sum(statuses.values()) == sum(cats.values()) == sum(stages.values()) > 0 and
              r.qualified_decisions == cats.get("authorized_boundary", 0) and
              r.global_decisions == cats.get("global", 0) and
              r.qualified_decisions + r.global_decisions == sum(stages.values()), "Decision accounting")
        check(r.permit_issues == stages.get("permit",0) == r.permit_revalidations + r.permit_invalidations and
              r.fallback_count == sum(json.loads(r.fallback_reasons).values()) and
              r.fallback_count == (0 if r.arm == "GLOBAL" else r.global_decisions), "Permit/fallback accounting")
        check((r.actual_control_delay_s,r.actual_retreat_amax) ==
              ((.10,4.) if r.domain == "out_of_bounds" else (.04,8.)), "Simulated actuator by domain")


def checked_rows(directory):
    manifest = source_manifest()
    require_lock(manifest, read_json(directory / "manifest.json"))
    baseline = baseline_snapshot()
    check(baseline == read_json(directory / "baseline-before.json") == read_json(directory.parent / "baseline-before.json"),
          "Frozen baseline content or mtime mismatch")
    record = roster_record(directory.name, manifest)
    check(read_json(directory / "roster.json") == record, "Registered roster mismatch")
    frame = pd.read_csv(directory / "rows.csv", dtype={"parent": str, "seed": str}, float_precision="round_trip")
    eq = directory.name == "equivalence"
    check(set(frame) == IDENTITY | (EQUIVALENCE if eq else PERFORMANCE), "Row schema mismatch")
    check_axes(frame, record)
    runtime = read_json(directory / "runtime.json")
    audits = read_json(directory / "audit-hashes.json")
    audit_files = {p.name: sha256(p) for p in (directory / "audit").iterdir()}
    check(set(audits) == {p["seed"]+".jsonl.gz" for p in record["parents"]} and audits == audit_files,
          "Audit file mismatch")
    expected = dict(roster=directory.name, parents=len(record["parents"]), rows=len(frame),
                    roster_sha256=record["roster_sha256"], rows_sha256=sha256(directory / "rows.csv"),
                    source_manifest_sha256=digest(manifest), source_after_sha256=digest(manifest),
                    benchmark_sha256=manifest["sha256"][BENCHMARK], baseline_sha256=digest(baseline),
                    audit_inventory_sha256=digest(audits), threads={k:"1" for k in THREADS})
    check(all(runtime[k] == v for k,v in expected.items()), "Runtime receipt mismatch")
    if eq:
        check_equivalence(frame)
    else:
        check_performance(frame)
    return frame, runtime


def verify_phase(directory):
    frame, runtime = checked_rows(directory)
    if directory.name == "equivalence":
        return dict(runtime=runtime, matched_rows=len(frame), fallback_rows=len(frame),
                    fallback_events=int(frame.events.sum()), references=frame.groupby(["parent","policy"]).ngroups,
                    compared_physical_digests=True)
    summaries = tables(frame)
    analysis = analysis_record(frame, runtime, summaries)
    check(read_json(directory / "analysis/analysis.json") == analysis, "Analysis differs from raw rows")
    for name, table in summaries.items():
        check((directory / "analysis" / f"{name}.csv").read_bytes() == table.to_csv(index=False,lineterminator="\n").encode(),
              f"Summary CSV mismatch: {name}")
    return dict(runtime=runtime, analysis=analysis)


def decide(known, equivalent):
    qualified = [dict(policy=r["policy"], arm=r["arm"]) for r in known
                 if r["arm"] in ("FAST_AUTH", "PARTIAL_AUTH") and r["completed"] > 0 and r["failed"] == 0]
    passed = bool(qualified and equivalent)
    return dict(confirmation_required=passed, qualifying_policy_arms=qualified,
                decision="RUN_CONFIRMATION" if passed else "ACTUATOR_QUALIFICATION_NECESSARY_BUT_INSUFFICIENT")


def confirmation_gate(root):
    dev = verify_phase(root / "development")
    eq = verify_phase(root / "equivalence")
    return decide(dev["analysis"]["known_summary"], eq["matched_rows"] == eq["fallback_rows"] == 960)


def study_record(root):
    phases = {name: verify_phase(root / name) for name in ("smoke","pilot","development","equivalence")}
    gate = decide(phases["development"]["analysis"]["known_summary"], phases["equivalence"]["matched_rows"] == 960)
    if gate["confirmation_required"]:
        phases["confirmation"] = verify_phase(root / "confirmation")
    else:
        check(not (root / "confirmation").exists(), "Unregistered confirmation")
    return dict(protocol="workcell-r-b2-study-v2", evidence_class="SYNTHETIC_FIXTURE_ONLY / registered development",
                benchmark="v0.12-g2-global", benchmark_contract=read_json(ROOT / BENCHMARK),
                source_manifest=source_manifest(), baseline_files=len(baseline_snapshot()),
                seed_audit=verify_disjointness(), phases=phases, gate=gate, qualification="BLOCKED_REAL_ACTUATOR_EVIDENCE",
                limitations=["Independent simulation parents are paired across arms and policies.",
                             "Known combines nominal and joint_shift. OOD uses the slow/weak plant.",
                             "Mock authorization requires independent physical evidence for hardware use.",
                             "Wall-clock percentiles pool measured controller calls. The model reserves 20 ms.",
                             "No selector ran. OOD completion does not establish robustness."])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase-dir", type=Path)
    parser.add_argument("--study", type=Path, default=STUDY)
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.phase_dir:
        verified = verify_phase(args.phase_dir)
        print(json.dumps(verified["runtime"], indent=2))
    elif args.gate:
        print(json.dumps(confirmation_gate(args.study), indent=2))
    else:
        result = study_record(args.study)
        if args.receipt:
            directory = args.study / "validation"
            logs = read_json(directory / "validation.json")
            for name in ("focused","test","preflight","verify-baseline","study-verifier"):
                log = directory / (name+".log")
                check(log.stat().st_size and logs[name] == dict(exit_code=0, sha256=sha256(log)), "Validation log " + name)
            result["validation"] = logs
            if args.write:
                write_json(args.receipt, result)
            else:
                check(read_json(args.receipt) == result, "Final receipt mismatch")
        print(json.dumps(dict(verified=list(result["phases"]), gate=result["gate"]), indent=2))


if __name__ == "__main__":
    main()
