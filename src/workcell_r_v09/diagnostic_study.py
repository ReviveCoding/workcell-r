"""Run the predeclared v0.9 causal/factor diagnostic study.

Example (from the workspace root):
  python -m workcell_r_v09.diagnostic_study --protocol ROOT_PROTOCOL --out OUTPUT

No policy is fitted or selected here. These diagnostic populations are not
certified. A source-hash check runs before and after every completed study.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd

from workcell_r_v08.environment import generate_episode
from .diagnostics import (FACTORS, query_diagnostics, actuator_factorial,
    make_factor_episode, runtime_config, evaluate_fixed_plan, compact_result,
    observation_hash)
from .observability import (stationary_source, branch_future, common_prefix_audit,
                            passive_processing_pause)
from .provenance import (ROOT, digest, plain, write_json, parent_seed,
                         check_source_hashes, source_hashes)


DIAGNOSTIC_CONFIG = {
    "version": "0.9-diagnostic-study-1",
    "run": 1901,
    "query_parents_per_domain": 120,
    "query_domains": ["nominal", "joint_shift", "out_of_bounds"],
    "query_stage_codes": {"nominal": 71, "joint_shift": 72, "out_of_bounds": 73},
    "actuator_parents": 240,
    "actuator_stage": 74,
    "actuator_domain": "joint_shift",
    "actual_actuator_delays": [.04, .10],
    "actual_retreat_accelerations": [8., 4.],
    "fixed_declared_delay": .04,
    "fixed_declared_retreat_acceleration": 8.,
    "nominal_plan_acceleration": 8.,
    "factor_parents": 120,
    "factor_stage": 75,
    "factor_base_domain": "joint_shift",
    "factors": list(FACTORS),
    "factor_query_actions": [0, 2],
    "include_environment_plus_actuator": True,
    "branch_pairs": 20,
    "branch_stage": 76,
    "branch_onset": .7,
    "branch_return": 1.7,
    "branch_query_actions": [0, 2],
    "passive_pause_parents": 120,
    "passive_pause_stage": 77,
    "passive_pause_domain": "joint_shift",
    "passive_pause_interval": [0., 1.],
    "scope": "paired causal and failure-mechanism diagnostics; no training, selection or population certification",
    "clock_scope": "v0.8 compatibility simulation clock; host times are separately measured and are not injected into these rollouts",
}

OWN_SOURCES = ["diagnostic_study.py", "diagnostics.py", "certification_v09.py",
               "observability.py", "provenance.py"]


def _write_csv(path, rows):
    p = Path(path)
    tmp = p.with_suffix(p.suffix+".tmp")
    pd.DataFrame(rows).to_csv(tmp, index=False)
    tmp.replace(p)


def _summary(rows, columns):
    df = pd.DataFrame(rows)
    output = []
    for key, g in df.groupby(columns, sort=False, dropna=False):
        if not isinstance(key, tuple):
            key = (key,)
        started = g.started.astype(bool)
        failed = g.failed.astype(bool)
        n_started = int(started.sum())
        output.append({**dict(zip(columns, key)), "n_rows": len(g),
            "n_independent_parents_in_slice": int(g.parent.nunique()),
            "n_started": n_started, "n_failed": int(failed.sum()),
            "n_failed_started": int((started & failed).sum()),
            "failure_all": float(failed.mean()),
            "failure_started": float((started & failed).sum()/n_started) if n_started else None,
            "completed": float((g.outcome == "completed").mean()),
            "safe_abort": float((g.outcome == "safe_abort").mean()),
            "deferred": float((g.outcome == "deferred").mean()),
            "loss": float(g.loss.mean()), "minimum_margin": float(g.minimum_margin.min()),
            "mean_host_evaluation_s": float(g.host_evaluation_seconds.mean()),
            "p95_parent_max_host_guard_call_s": float(g.host_guard_max_seconds.quantile(.95)),
            "host_timing_scope": "shared-host descriptive timing, not independent latency certification"})
    return output


def _paired_effect(rows, left, right, column="policy", by=("domain",)):
    """Exact paired sample means and transition counts; no inferential claim."""
    df = pd.DataFrame(rows)
    output = []
    groups = df.groupby(list(by), sort=False, dropna=False) if by else [((), df)]
    for key, group in groups:
        if not isinstance(key, tuple):
            key = (key,)
        a = group[group[column] == left].set_index("parent")
        b = group[group[column] == right].set_index("parent")
        if len(a) == 0 or len(b) == 0:
            continue
        if not a.index.is_unique or not b.index.is_unique or set(a.index) != set(b.index):
            raise ValueError("Diagnostic comparison lost paired parent identity")
        b = b.loc[a.index]
        ac, bc = a.outcome.eq("completed").to_numpy(), b.outcome.eq("completed").to_numpy()
        af, bf = a.failed.astype(bool).to_numpy(), b.failed.astype(bool).to_numpy()
        output.append({**dict(zip(by, key)), "left": left, "right": right,
                       "n_paired_parents": len(a),
                       "completion_difference": float(np.mean(ac.astype(int)-bc.astype(int))),
                       "failure_all_difference": float(np.mean(af.astype(int)-bf.astype(int))),
                       "loss_difference": float(np.mean(a.loss.to_numpy()-b.loss.to_numpy())),
                       "left_only_completion": int((ac & ~bc).sum()),
                       "right_only_completion": int((~ac & bc).sum()),
                       "left_only_failure": int((af & ~bf).sum()),
                       "right_only_failure": int((~af & bf).sum()),
                       "inference": "descriptive paired diagnostic; no multiple-test performance claim"})
    return output


def run_query(config):
    rows, checks = [], []
    for domain in config["query_domains"]:
        for i in range(config["query_parents_per_domain"]):
            seed = parent_seed(config["run"], config["query_stage_codes"][domain], i)
            e = generate_episode(seed, domain, with_labels=False)
            result = query_diagnostics(e)
            rows.extend({"study": "query", "run": config["run"], **r} for r in result["rows"])
            checks.extend(result["matched_content_checks"])
    effects = []
    for left, right in (("reinterpret", "reinterpret_content_hidden"),
                        ("fresh", "fresh_response_hidden"),
                        ("fresh", "fresh_all_query_content_hidden"),
                        ("reuse_wait_reinterpret", "fixed_reuse"),
                        ("reuse_wait_fresh", "fixed_reuse")):
        effects.extend(_paired_effect(rows, left, right))
    return rows, {"matched_content_checks": checks, "paired_effects": effects,
                  "all_matched_physical_paths_equal": all(c["same_physical_path"] and c["same_outcome"] for c in checks),
                  "unique_parents": len({r["parent"] for r in rows}),
                  "timing_scope": result["timing_scope"]}, _summary(rows, ["domain", "policy"])


def run_actuator(config):
    rows, checks = [], []
    for i in range(config["actuator_parents"]):
        seed = parent_seed(config["run"], config["actuator_stage"], i)
        e = generate_episode(seed, config["actuator_domain"], with_labels=False)
        result = actuator_factorial(e, action=0)
        rows.extend({"study": "actuator", "run": config["run"], **r} for r in result)
        checks.append({"parent": seed,
                       "nominal_plan_unchanged": len({r["nominal_plan_sha256"] for r in result}) == 1,
                       "observations_unchanged": len({r["observation_bank_sha256"] for r in result}) == 1,
                       "obstacle_path_unchanged": len({r["obstacle_path_sha256"] for r in result}) == 1})
    effects = []
    baseline = "delay_0.04_brake_8_fixed_declaration"
    for delay in config["actual_actuator_delays"]:
        for brake in config["actual_retreat_accelerations"]:
            fixed = f"delay_{delay:.2f}_brake_{brake:.0f}_fixed_declaration"
            matched = f"delay_{delay:.2f}_brake_{brake:.0f}_matched_declaration"
            if fixed != baseline:
                effects.extend(_paired_effect(rows, fixed, baseline))
            effects.extend(_paired_effect(rows, matched, fixed))
    return rows, {"pairing_checks": checks, "paired_effects": effects,
                  "all_fixed_inputs_equal": all(all(v for k, v in c.items() if k != "parent") for c in checks),
                  "unique_parents": len(checks),
                  "declaration_scope": "matched plant parameters are diagnostic oracle declarations, not an online estimate or interval guarantee"}, _summary(rows, ["domain", "policy"])


def run_factors(config):
    rows, checks = [], []
    for i in range(config["factor_parents"]):
        seed = parent_seed(config["run"], config["factor_stage"], i)
        base = make_factor_episode(seed, config["factor_base_domain"], "baseline")
        for factor in config["factors"]:
            e = base if factor == "baseline" else make_factor_episode(seed, config["factor_base_domain"], factor)
            same_map = (np.array_equal(base.map_diagnostics["old_estimated_poses"], e.map_diagnostics["old_estimated_poses"])
                        and np.array_equal(base.map_diagnostics["revised_estimated_poses"], e.map_diagnostics["revised_estimated_poses"]))
            checks.append({"parent": seed, "factor": factor, "case_unchanged": base.case == e.case,
                           "query_start_times_unchanged": bool(np.array_equal(base.query_starts, e.query_starts)),
                           "dwell_unchanged": base.dwell == e.dwell, "map_unchanged": bool(same_map),
                           "obstacle_path_unchanged": bool(np.array_equal(base.obstacle.positions, e.obstacle.positions)),
                           "unchanged_path_required": factor in ("baseline", "sensor_only", "latency_only")})
            plant_variants = [(factor, runtime_config("nominal"))]
            if factor == "all_environment" and config["include_environment_plus_actuator"]:
                plant_variants.append(("all_environment_plus_actuator", runtime_config("out_of_bounds")))
            for label, plant in plant_variants:
                for action in config["factor_query_actions"]:
                    name = "fixed_reuse" if action == 0 else "fixed_fresh"
                    result = evaluate_fixed_plan(e.obstacle, e.observations_for_action(action),
                                                 float(e.query_starts[action]), e.dwell,
                                                 name=name, config=plant)
                    row = compact_result(e, result, query_action=action)
                    row.update(study="factors", run=config["run"], factor=label,
                               true_max_obstacle_speed=e.motion_diagnostics["maximum_true_speed"],
                               true_max_obstacle_acceleration=e.motion_diagnostics["maximum_true_acceleration"],
                               sensor_bound_misses=e.sensor_diagnostics["bound_miss_count"],
                               observation_bank_sha256=observation_hash(e.observations_for_action(action)))
                    rows.append(row)
    effects = []
    labels = list(config["factors"])+(["all_environment_plus_actuator"] if config["include_environment_plus_actuator"] else [])
    for factor in labels:
        if factor != "baseline":
            effects.extend(_paired_effect(rows, factor, "baseline", column="factor", by=("domain", "policy")))
    all_pairing = all(c["case_unchanged"] and c["query_start_times_unchanged"] and c["dwell_unchanged"]
                      and c["map_unchanged"] and (not c["unchanged_path_required"] or c["obstacle_path_unchanged"])
                      for c in checks)
    return rows, {"factor_pairing_checks": checks, "all_required_pairing_checks_pass": all_pairing,
                  "paired_effects": effects, "unique_parents": config["factor_parents"],
                  "scope": "one-factor and declared composite challenge; same latent parent draws, no certification"}, _summary(rows, ["domain", "factor", "policy"])


def run_branches(config):
    rows, checks = [], []
    for i in range(config["branch_pairs"]):
        requested_seed = parent_seed(config["run"], config["branch_stage"], i)
        base = stationary_source(requested_seed)
        branch = branch_future(base, onset=config["branch_onset"], return_at=config["branch_return"])
        check = common_prefix_audit(base, branch, config["branch_onset"])
        checks.append({"requested_parent": requested_seed, "actual_parent": base.seed,
                       "selection_offset": int(base.seed-requested_seed), **check})
        for label, e in (("stationary", base), ("future_intrusion", branch)):
            for action in config["branch_query_actions"]:
                name = "fixed_reuse" if action == 0 else "fixed_fresh"
                result = evaluate_fixed_plan(e.obstacle, e.observations_for_action(action),
                                             float(e.query_starts[action]), e.dwell, name=name,
                                             config=runtime_config("nominal"))
                row = compact_result(e, result, query_action=action)
                row.update(study="branches", run=config["run"], branch=label,
                           requested_parent=requested_seed,
                           constructed_nominal_failed=bool(e.nominal_failure[action]))
                rows.append(row)
    effects = _paired_effect(rows, "future_intrusion", "stationary", column="branch", by=("policy",))
    return rows, {"common_prefix_checks": checks, "all_prefixes_equal": all(c["passed"] for c in checks),
                  "paired_effects": effects, "constructed_parent_pairs": len(checks),
                  "unique_selected_parent_ids": len({c["actual_parent"] for c in checks}),
                  "scope": "constructed stationary-source branch pairs; selected sources and pairs are not IID main benchmark episodes"}, _summary(rows, ["branch", "policy"])


def run_pause(config):
    rows, checks = [], []
    for i in range(config["passive_pause_parents"]):
        seed = parent_seed(config["run"], config["passive_pause_stage"], i)
        original = generate_episode(seed, config["passive_pause_domain"], with_labels=False)
        e = passive_processing_pause(original, *config["passive_pause_interval"])
        result = query_diagnostics(e)
        rows.extend({"study": "passive_pause", "run": config["run"], **r} for r in result["rows"])
        checks.extend(result["matched_content_checks"])
    effects = []
    for left, right in (("fresh", "fresh_response_hidden"),
                        ("fresh", "fresh_all_query_content_hidden"),
                        ("reinterpret", "reinterpret_content_hidden")):
        effects.extend(_paired_effect(rows, left, right))
    return rows, {"matched_content_checks": checks, "paired_effects": effects,
                  "n_controls_with_changed_physical_path": sum(not c["same_physical_path"] for c in checks),
                  "unique_parents": config["passive_pause_parents"],
                  "scope": "synthetic passive-channel pause [0,1); paid query channel remains available; separate from main IID population"}, _summary(rows, ["domain", "policy"])


STUDIES = {"query": run_query, "actuator": run_actuator, "factors": run_factors,
           "branches": run_branches, "passive_pause": run_pause}


def _load_source_guard(protocol_path):
    if protocol_path is None:
        return source_hashes(OWN_SOURCES), None
    p = Path(protocol_path)
    content = json.loads(p.read_text())
    frozen = content.get("sources", content.get("source_hashes"))
    if not isinstance(frozen, dict) or any(name not in frozen for name in OWN_SOURCES):
        raise ValueError("Root protocol must include the diagnostic study and its source dependencies")
    if "diagnostic_config" in content and content["diagnostic_config"] != DIAGNOSTIC_CONFIG:
        raise ValueError("Root diagnostic configuration differs from fixed study configuration")
    return frozen, {"path": str(p.resolve()), "sha256": digest(p)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--protocol")
    parser.add_argument("--studies", nargs="+", choices=list(STUDIES), default=list(STUDIES))
    parser.add_argument("--development-smoke", action="store_true")
    args = parser.parse_args(argv)
    if not args.protocol and not args.development_smoke:
        parser.error("A final diagnostic run requires --protocol")
    sources, root_protocol = _load_source_guard(args.protocol)
    check_source_hashes(sources)
    config = dict(DIAGNOSTIC_CONFIG)
    if args.development_smoke:
        for key in ("query_parents_per_domain", "actuator_parents", "factor_parents", "passive_pause_parents"):
            config[key] = 2
        config["branch_pairs"] = 2
        config["run"] = 1999
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    protocol = {"config": config, "sources": sources, "root_protocol": root_protocol,
                "development_smoke": args.development_smoke,
                "created_unix": time.time(), "study_order": args.studies}
    frozen_path = out/"diagnostic_protocol.json"
    if frozen_path.exists():
        saved = json.loads(frozen_path.read_text())
        for key in ("config", "sources", "root_protocol", "development_smoke", "study_order"):
            if saved[key] != protocol[key]:
                raise RuntimeError("Existing diagnostic protocol differs; choose a new output directory")
    else:
        write_json(frozen_path, protocol)
    all_results = []
    for name in args.studies:
        check_source_hashes(sources)
        complete_path = out/f"{name}_complete.json"
        if complete_path.exists():
            completed = json.loads(complete_path.read_text())
            for filename, expected in completed["artifacts"].items():
                if digest(out/filename) != expected:
                    raise RuntimeError("Completed study artifact changed: "+filename)
            all_results.append(completed)
            print(json.dumps({"study": name, "status": "reused_verified_complete"}), flush=True)
            continue
        start = time.perf_counter()
        rows, checks, summary = STUDIES[name](config)
        check_source_hashes(sources)
        raw_path, check_path, summary_path = out/f"{name}_rows.csv", out/f"{name}_checks.json", out/f"{name}_summary.json"
        for p in (raw_path, check_path, summary_path):
            if p.exists():
                raise RuntimeError("Incomplete prior outputs exist; preserve them and use a new output directory: "+str(p))
        _write_csv(raw_path, rows)
        write_json(check_path, checks)
        write_json(summary_path, summary)
        result = {"study": name, "status": "complete", "rows": len(rows),
                  "unique_parent_ids": len({r["parent"] for r in rows}),
                  "elapsed_host_seconds": time.perf_counter()-start,
                  "artifacts": {p.name: digest(p) for p in (raw_path, check_path, summary_path)},
                  "source_guard_passed_before_after": True,
                  "inference_scope": "diagnostic only, no certification"}
        write_json(complete_path, result)
        all_results.append(result)
        print(json.dumps(plain(result)), flush=True)
    check_source_hashes(sources)
    write_json(out/"diagnostic_completion.json", {"status": "complete", "config": config,
               "root_protocol": root_protocol, "development_smoke": args.development_smoke,
               "studies": all_results, "total_rows": sum(x["rows"] for x in all_results),
               "no_final_policy_training_or_selection": True})


if __name__ == "__main__":
    main()
