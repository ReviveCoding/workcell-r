#!/usr/bin/env python3
"""Read-only audit of the registered v0.8 artifacts; never fits or selects anew.

Default output is JSON on stdout. ``--write-report PATH`` is the sole optional
write. The test-set forecasts are reproduced with frozen fitted models. Exact
binomial certificate calculations are independently reconstructed from the
saved certification outcomes, rather than calling the certification function.
"""
from __future__ import annotations

import os
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_key, "1")

import argparse
import ast
import hashlib
import json
import math
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from scipy.stats import beta, binom

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from audit_checks import verify_preserved_baselines
from risk_policy import predict_risk, predict_query_values, predict_cdf


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def array_sha(array):
    x = np.ascontiguousarray(array)
    h = hashlib.sha256(str((x.dtype.str, x.shape)).encode())
    h.update(x.tobytes())
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def load_npz(path):
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


def truth_column(series):
    if series.dtype == bool:
        return series.to_numpy(bool)
    converted = series.map({True: True, False: False, "True": True, "False": False,
                            "true": True, "false": False, 0: False, 1: True})
    if converted.isna().any():
        raise ValueError("Nonbinary or missing boolean outcome column")
    return converted.to_numpy(bool)


class Checks:
    def __init__(self):
        self.count = 0
        self.failures = []
        self.max_errors = {}

    def require(self, condition, name, detail=None):
        self.count += 1
        if not bool(condition):
            self.failures.append({"check": name, "detail": detail})
        return bool(condition)

    def close(self, left, right, name, tolerance=1e-12):
        a, b = np.asarray(left, float), np.asarray(right, float)
        if not self.require(a.shape == b.shape, name + ":shape", [list(a.shape), list(b.shape)]):
            return False
        finite = np.isfinite(a) & np.isfinite(b)
        special_ok = ((np.isnan(a) & np.isnan(b)) | (np.isposinf(a) & np.isposinf(b)) |
                      (np.isneginf(a) & np.isneginf(b)))
        error = float(np.max(np.abs(a[finite]-b[finite]))) if finite.any() else 0.0
        self.max_errors[name] = error
        return self.require(np.all(finite | special_ok) and error <= tolerance, name,
                            {"maximum_absolute_error": error, "tolerance": tolerance})


def metrics(frame):
    rows = []
    for keys, g in frame.groupby(["seed", "split", "domain", "policy"], sort=False):
        ex, bad = truth_column(g.started), truth_column(g.failed)
        n, selected = len(g), int(ex.sum())
        row = dict(zip(("seed", "split", "domain", "policy"), keys))
        row.update(n=n, n_started=selected, n_failed=int(bad.sum()),
                   n_failed_started=int((bad & ex).sum()),
                   failure_all=float(bad.mean()),
                   failure_started=float((bad & ex).sum()/selected) if selected else np.nan,
                   completed=float((g.outcome == "completed").mean()),
                   safe_abort=float((g.outcome == "safe_abort").mean()),
                   deferred=float((g.outcome == "deferred").mean()), loss=float(g.loss.mean()),
                   observations_used=float(g.observations_used.mean()), guard_checks=float(g.guard_checks.mean()),
                   query_cost=float(g.query_cost.mean()), fresh_rate=float((g.action == 2).mean()),
                   minimum_margin=float(g.minimum_margin.min()))
        rows.append(row)
    return pd.DataFrame(rows)


def compare_frame(actual, expected, keys, check, name, *, columns=None):
    if not check.require(not actual.duplicated(keys).any(), name + ":unique_actual_keys"):
        return
    if not check.require(not expected.duplicated(keys).any(), name + ":unique_expected_keys"):
        return
    a, b = actual.set_index(keys).sort_index(), expected.set_index(keys).sort_index()
    if not check.require(a.index.equals(b.index), name + ":key_set"):
        return
    for column in (columns or list(b.columns)):
        if not check.require(column in a, name + ":column:" + column):
            continue
        if pd.api.types.is_numeric_dtype(b[column]) or pd.api.types.is_bool_dtype(b[column]):
            check.close(a[column], b[column], name + ":" + column)
        else:
            equal = (a[column].fillna("<missing>").astype(str).to_numpy() ==
                     b[column].fillna("<missing>").astype(str).to_numpy())
            check.require(equal.all(), name + ":" + column)


def audit_outcomes(frame, data, extra, config, check, name):
    policies = config["policies"]
    ids = data["episode_seed"]
    check.require(len(frame) == len(ids)*len(policies), name + ":row_count")
    check.require(set(frame.parent) == set(ids), name + ":parent_set")
    check.require(set(frame.policy) == set(policies), name + ":policy_set")
    check.require(not frame.duplicated(["parent", "policy"]).any(), name + ":paired_unique_rows")
    check.require((frame.groupby("parent").policy.nunique() == len(policies)).all(), name + ":all_policies_per_parent")
    ex, bad, aborted = map(truth_column, (frame.started, frame.failed, frame.aborted))
    states = np.where(bad, "failed", np.where(~ex, "deferred", np.where(aborted, "safe_abort", "completed")))
    check.require(np.array_equal(states, frame.outcome.to_numpy()), name + ":exhaustive_outcomes")
    check.require(not np.any(aborted & ~ex), name + ":abort_requires_started_task")
    margins = frame.minimum_margin.to_numpy(float)
    definite = np.abs(margins) > 1e-10
    check.require(np.array_equal(bad[definite], (margins < 0)[definite]), name + ":continuous_margin_sign")
    check.require(np.array_equal(bad, frame.first_violation.notna().to_numpy()), name + ":first_violation_presence")
    check.require(((frame.first_violation.dropna() >= -1e-10) &
                   (frame.first_violation.dropna() <= 5.+1e-10)).all(), name + ":violation_horizon")
    for column in ("observations_used", "guard_checks", "monitor_checks"):
        values = frame[column].to_numpy(float)
        check.require(np.all(values >= 0) and np.all(values == np.floor(values)), name + ":integer_" + column)
    check.require((frame.observations_used <= frame.guard_checks).all(), name + ":unique_observation_limit")
    check.require((frame.monitor_checks <= frame.guard_checks).all(), name + ":monitor_check_limit")
    action = frame.action.to_numpy(int)
    check.require(np.all((action >= 0) & (action <= 3)), name + ":action_range")
    q = np.r_[config["query_cost"], 0.][action]
    check.close(frame.query_cost, q, name + ":query_cost")
    expected_loss = (q + config["failure_cost"]*bad +
                     config["defer_cost"]*(states == "deferred") +
                     config["abort_cost"]*(states == "safe_abort") +
                     config["processed_observation_cost"]*frame.observations_used.to_numpy(float) +
                     config["guard_check_cost"]*frame.guard_checks.to_numpy(float))
    check.close(frame.loss, expected_loss, name + ":loss_identity")
    by_id = {int(p): i for i, p in enumerate(ids)}
    idx = np.array([by_id[int(p)] for p in frame.parent])
    check.require(np.array_equal(frame["case"].to_numpy(), data["case"][idx]), name + ":case_mapping")
    check.require(np.array_equal(frame.domain.to_numpy(str), data["domain"][idx]), name + ":domain_mapping")
    expected_probability = np.where(action < 3, extra["probability"][idx, np.minimum(action, 2)], np.nan)
    check.close(frame.predicted_risk, expected_probability, name + ":row_probability")
    action_columns = {
        "adaptive_open_risk": extra["selected_open"], "adaptive_start_risk": extra["selected_open"],
        "adaptive_warning_risk": extra["selected_open"], "adaptive_closed_risk": extra["selected_open"],
        "reinterpret_closed": np.ones(len(ids), int), "fresh_closed": np.full(len(ids), 2),
        "adaptive_closed_value": extra["selected_closed"], "adaptive_closed_hazard": extra["selected_closed"],
        "always_defer": np.full(len(ids), 3),
    }
    for policy in policies:
        subset = frame[frame.policy == policy].set_index("parent").reindex(ids)
        check.close(subset.action, action_columns[policy], name + ":selected_action:" + policy, 0)
    return int((~definite).sum())


def reproduce_predictions(models, data, config, check, name):
    p = predict_risk(models["risk"], data["post"])
    q = np.asarray(config["query_cost"])
    vo = np.column_stack((predict_query_values(models["open_critic"], data["pre"], lower=q, upper=q+20), np.ones(len(p))))
    vc = np.column_stack((predict_query_values(models["closed_critic"], data["pre"], lower=q, upper=q+21), np.ones(len(p))))
    cdf = predict_cdf(models["hazard"], data["post"].reshape(-1, data["post"].shape[-1])).reshape(len(p), 3, -1)
    expected = {"probability": p, "value_open": vo, "value_closed": vc,
                "selected_open": vo.argmin(axis=1), "selected_closed": vc.argmin(axis=1), "hazard_cdf": cdf}
    for key, value in expected.items():
        check.close(data[key], value, name + ":reload_" + key)
    check.require((np.diff(cdf, axis=2) >= -1e-14).all(), name + ":cdf_monotonic")
    return expected


def independent_certificate(frame, certificate, config, check, name):
    names = config["certificate_candidates"]
    parent = frame.drop_duplicates("parent").set_index("parent").sort_index()
    labels = config["case_names"]
    masks = {"all": np.ones(len(parent), bool)}
    masks.update({d: parent.domain.to_numpy() == d for d in ("nominal", "joint_shift")})
    masks.update({c: parent["case"].to_numpy() == i for i, c in enumerate(labels)})
    masks.update({d+"__"+c: (parent.domain.to_numpy() == d) & (parent["case"].to_numpy() == i)
                  for d in ("nominal", "joint_shift") for i, c in enumerate(labels)})
    check.require(list(masks) == config["certificate_groups"], name + ":registered_groups")
    alpha, delta = config["certificate"]["alpha"], config["certificate"]["delta"]
    comparisons = len(names)*len(masks)
    local_delta = delta/comparisons
    check.require(certificate["registered_comparisons"] == comparisons, name + ":family_size")
    check.close(certificate["per_comparison_delta"], local_delta, name + ":tail_allocation")
    check.require(certificate["parent_episodes"] == len(parent), name + ":parent_count")
    check.require(certificate["assumptions_satisfied"] and certificate["unique_independent_unit_ids"], name + ":declared_assumptions")
    check.require(all(certificate["assumptions"].values()), name + ":all_assumptions_affirmed")
    accepted = []
    records = {p["policy"]: p for p in certificate["policies"]}
    check.require(list(records) == names, name + ":candidate_order")
    for policy in names:
        g = frame[frame.policy == policy].set_index("parent").reindex(parent.index)
        ex, bad = truth_column(g.started), truth_column(g.failed)
        stored = {r["group"]: r for r in records[policy]["groups"]}
        check.require(list(stored) == list(masks), name + ":group_order:" + policy)
        all_pass = True
        for group, mask in masks.items():
            selected = ex & mask
            n, k = int(selected.sum()), int((selected & bad).sum())
            upper = 1.0 if not n or k == n else float(beta.ppf(1.0-local_delta, k+1, n-k))
            pv = float(binom.cdf(k, n, alpha)) if n else 1.0
            rec = stored[group]
            prefix = name + ":" + policy + ":" + group
            check.require((rec["n_parents"], rec["n_executed"], rec["n_failed_executed"]) == (int(mask.sum()), n, k), prefix + ":counts")
            check.close(rec["risk_upper_bound"], upper, prefix + ":upper", 2e-12)
            check.close(rec["exact_lower_tail_p_value"], pv, prefix + ":pvalue")
            empirical = np.nan if not n else k/n
            check.close(np.nan if rec["empirical_conditional_risk"] is None else rec["empirical_conditional_risk"], empirical, prefix + ":selected_risk")
            enough = n >= config["certificate"]["min_executions"]
            passed = enough and upper <= alpha
            check.require(rec["enough_executions"] == enough and rec["bound_pass"] == passed, prefix + ":decision")
            check.require(rec["n_failed_without_execution"] == int((mask & ~ex & bad).sum()), prefix + ":failure_without_start")
            all_pass &= passed
        check.require(records[policy]["all_group_bounds_pass"] == all_pass, name + ":policy_pass:" + policy)
        check.require(records[policy]["certified_under_declared_assumptions"] == all_pass, name + ":certificate_pass:" + policy)
        if all_pass:
            accepted.append(policy)
    check.require(certificate["certified_policy_names"] == accepted, name + ":accepted_family")
    utility = (-frame.groupby("policy").loss.mean()).to_dict()
    for policy, value in utility.items():
        check.close(certificate["utility_negative_loss"][policy], value, name + ":utility:" + policy)
    chosen = max(accepted, key=lambda p: utility[p]) if accepted else None
    check.require(certificate["selected_policy"] == chosen, name + ":registered_selection")
    return chosen


def audit_feature_boundary(check):
    from environment import FEATURE_NAMES
    tree = ast.parse((ROOT/"environment.py").read_text())
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_features")
    forbidden = {"case", "onset", "obstacle", "nominal_failure", "nominal_hit_time", "actual_error_for_audit", "bound_miss_for_audit"}
    observed_names = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
    literal_keys = {n.value for n in ast.walk(function) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    check.require(not forbidden.intersection(observed_names | literal_keys), "feature_function_no_latent_or_future_target_access")
    check.require(len(FEATURE_NAMES) == 55, "observed_feature_dimension_55")
    check.require(not any(any(k in n for k in ("onset", "case", "true_error", "failed", "hit_time")) for n in FEATURE_NAMES), "feature_schema_no_target_names")
    return {"feature_count": len(FEATURE_NAMES), "checked_function": "environment._features",
            "scope": "static API/source check and saved input replay; not a universal proof of absence of leakage"}


def verify(results: Path) -> dict:
    check = Checks()
    report = {"complete": False, "status": "INCOMPLETE", "results": str(results.resolve()),
              "verifier_sha256": sha(__file__), "read_only": True,
              "scope": "artifact/model arithmetic verification; no retraining or test-driven selection",
              "runs": [], "limitations": [
                  "Binomial certificates depend on the registered independent-episode and fixed-mixture assumptions.",
                  "Selection-before-test is checked using frozen source order and recorded freeze flags/hashes, not an external timestamp attestation.",
                  "Stored independent continuous-geometry audits cover their registered sample; all rows receive arithmetic and sign checks.",
                  "Exploratory bootstrap interval endpoints are not regenerated; paired mean differences and interval ordering are checked.",
              ]}
    protocol_path = results/"protocol.json"
    if not protocol_path.is_file():
        report["failures"] = [{"check": "protocol_exists", "detail": str(protocol_path)}]
        return report
    protocol = read_json(protocol_path)
    config = protocol["config"]
    check.require(not protocol.get("smoke", True), "locked_study_not_development_smoke")
    for name, expected_hash in protocol["sources"].items():
        check.require((ROOT/name).is_file() and sha(ROOT/name) == expected_hash, "frozen_source:" + name)
    preservation = verify_preserved_baselines(ROOT.parent)
    check.require(preservation["passed"], "v06_v07_preserved", preservation)
    check.require(sha(ROOT.parent/"workcell_r_v07/MANIFEST.json") == protocol["old_manifest_sha256"], "v07_manifest_identity")
    report["preservation"] = preservation
    report["feature_boundary"] = audit_feature_boundary(check)
    source = (ROOT/"experiment.py").read_text()
    run_source = source[source.index("def run_seed("):source.index("def aggregate(")]
    check.require(run_source.index("'model_freeze.json'") < run_source.index("cert_episodes,cert_data=make_data"), "source_model_freeze_before_certification")
    check.require(run_source.index("'selection_freeze.json'") < run_source.index("for j,domain in enumerate"), "source_selection_freeze_before_test")
    check.close(config["certificate"]["delta"]*len(config["seeds"]), config["certificate_across_runs"]["union_family_error_probability"], "five_run_error_allocation")
    check.require(len(config["seeds"]) == config["certificate_across_runs"]["registered_runs"], "registered_run_count")
    all_ids = set(); all_test_frames = []; all_run_metrics = []; certificates = []
    selection_expected = []; tested_parents = 0; near_contact_rows = 0
    for seed in config["seeds"]:
        dest = results/f"run_{seed}"
        if not check.require((dest/"complete.json").is_file(), f"run_{seed}:complete_marker"):
            continue
        try:
            complete = read_json(dest/"complete.json")
            check.require(complete["seed"] == seed and complete["source_frozen"], f"run_{seed}:complete_metadata")
            check.require(complete["counts"] == config["counts"], f"run_{seed}:registered_counts")
            model_freeze, selection_freeze = read_json(dest/"model_freeze.json"), read_json(dest/"selection_freeze.json")
            model_hash = sha(dest/"models.joblib")
            check.require(model_hash == model_freeze["sha256"] == complete["model_sha256"], f"run_{seed}:model_hash")
            check.require(model_freeze["before_policy_certification"] is True, f"run_{seed}:model_freeze_flag")
            check.require(selection_freeze["before_any_test_generation"] is True, f"run_{seed}:selection_freeze_flag")
            check.require(sha(dest/"policy_certificate.json") == selection_freeze["certificate_sha256"], f"run_{seed}:certificate_hash")
            models = joblib.load(dest/"models.joblib")
            stages = [("train", 0, "nominal", config["counts"]["train"]),
                      ("probability_calibration", 1, "mixture", config["counts"]["probability_calibration"]),
                      ("value", 2, "mixture", config["counts"]["value"]),
                      ("policy_certification", 3, "mixture", config["counts"]["policy_certification"])]
            stages += [("test_"+d, 5+j, d, config["counts"]["stress"] if d == "out_of_bounds" else config["counts"]["test_per_domain"])
                       for j, d in enumerate(("nominal", "joint_shift", "out_of_bounds"))]
            data_by_stage = {}
            from environment import generate_episode
            for stage, stage_index, domain, n in stages:
                data = load_npz(dest/(stage+".npz")); data_by_stage[stage] = data
                ids = data["episode_seed"]
                prefix = f"run_{seed}:{stage}"
                check.require(len(ids) == n and len(np.unique(ids)) == n, prefix + ":unique_parent_count")
                check.require(not set(map(int, ids)).intersection(all_ids), prefix + ":global_parent_disjointness")
                all_ids.update(map(int, ids))
                check.require(np.array_equal(ids, seed*100000+stage_index*10000+np.arange(n)), prefix + ":registered_seed_schedule")
                if domain == "mixture":
                    rng = np.random.default_rng(np.random.SeedSequence([seed, stage_index, 44011229]))
                    expected_domain = np.where(rng.random(n) < .5, "nominal", "joint_shift")
                else:
                    expected_domain = np.repeat(domain, n)
                check.require(np.array_equal(data["domain"], expected_domain), prefix + ":source_sampling")
                check.require(data["post"].shape == (n, 3, 55) and data["pre"].shape == (n, 55), prefix + ":feature_shapes")
                check.close(data["pre"], data["post"][:, 0], prefix + ":pre_is_reuse_only", 0)
                check.require(np.array_equal(data["failed"], data["minimum"] < 0), prefix + ":nominal_label_sign")
                check.require(np.array_equal(data["failed"], np.isfinite(data["hit_time"])), prefix + ":nominal_event_observed")
                check.close(data["censor_time"], 5.-data["starts"], prefix + ":censor_times")
                check.require(np.all(data["hit_time"][data["failed"]] >= -1e-10) and
                              np.all(data["hit_time"][data["failed"]] <= data["censor_time"][data["failed"]]+1e-10), prefix + ":event_within_horizon")
                # A small deterministic feature roundtrip checks the saved raw
                # parent identity without replaying or fitting the entire study.
                for index in sorted(set((0, n//2, n-1))):
                    episode = generate_episode(int(ids[index]), str(data["domain"][index]), with_labels=False, with_observations=False)
                    check.close(episode.post_features, data["post"][index], prefix + f":feature_roundtrip_{index}", 0)
                    check.close(episode.query_starts, data["starts"][index], prefix + f":start_roundtrip_{index}", 0)
            train, cal, value = (data_by_stage[k] for k in ("train", "probability_calibration", "value"))
            risk_meta = models["risk"].metadata
            for k, value_array in (("train_feature_sha256", train["post"]), ("train_label_sha256", train["failed"]),
                                   ("calibration_feature_sha256", cal["post"]), ("calibration_label_sha256", cal["failed"])):
                check.require(risk_meta[k] == array_sha(value_array), f"run_{seed}:model_training_identity:{k}")
            check.require(risk_meta["parent_disjointness_checked"], f"run_{seed}:risk_split_guard")
            vp = predict_risk(models["risk"], value["post"])
            check.close(value["probability"], vp, f"run_{seed}:value_probability")
            expected_open = np.asarray(config["query_cost"])[None, :] + config["failure_cost"]*(vp <= config["risk_threshold"])*value["failed"] + config["defer_cost"]*(vp > config["risk_threshold"])
            check.close(value["open_cost"], expected_open, f"run_{seed}:open_value_target")
            value_frame = pd.read_csv(dest/"value_outcomes.csv")
            check.require(len(value_frame) == 3*len(value["episode_seed"]) and not value_frame.duplicated(["parent", "action"]).any(), f"run_{seed}:value_pairing")
            if check.require("guard_checks" in value_frame, f"run_{seed}:value_guard_cost_is_recorded"):
                state_cost = value_frame.outcome.map({"failed": config["failure_cost"], "deferred": config["defer_cost"], "safe_abort": config["abort_cost"], "completed": 0.})
                expected_value_cost = (np.asarray(config["query_cost"])[value_frame.action.to_numpy(int)] + state_cost.to_numpy() +
                                       config["processed_observation_cost"]*value_frame.observations_used.to_numpy() +
                                       config["guard_check_cost"]*value_frame.guard_checks.to_numpy())
                check.close(value_frame.loss, expected_value_cost, f"run_{seed}:closed_value_cost_identity")
            value_matrix = value_frame.pivot(index="parent", columns="action", values="loss").reindex(index=value["episode_seed"], columns=[0, 1, 2]).to_numpy()
            check.close(value["closed_cost"], value_matrix, f"run_{seed}:closed_value_targets")
            for key, target in (("open_critic", "open_cost"), ("closed_critic", "closed_cost")):
                check.require(models[key].metadata["pre_feature_sha256"] == array_sha(value["pre"]), f"run_{seed}:{key}:pre_features")
                check.require(models[key].metadata["cost_target_sha256"] == array_sha(value[target]), f"run_{seed}:{key}:target_identity")
            hm = models["hazard"].metadata
            check.require(hm["feature_sha256"] == array_sha(train["post"].reshape(-1, 55)), f"run_{seed}:hazard_feature_identity")
            check.require(hm["hit_target_sha256"] == array_sha(train["hit_time"].ravel()), f"run_{seed}:hazard_hit_identity")
            check.require(hm["censor_target_sha256"] == array_sha(train["censor_time"].ravel()), f"run_{seed}:hazard_censor_identity")
            cert_data = data_by_stage["policy_certification"]
            extra = reproduce_predictions(models, cert_data, config, check, f"run_{seed}:certification")
            cert_frame = pd.read_csv(dest/"policy_certification_outcomes.csv")
            near_contact_rows += audit_outcomes(cert_frame, cert_data, extra, config, check, f"run_{seed}:certification")
            certificate = read_json(dest/"policy_certificate.json")
            chosen = independent_certificate(cert_frame, certificate, config, check, f"run_{seed}:certificate")
            check.require(selection_freeze["selected_policy"] == complete["selected_policy"] == chosen, f"run_{seed}:frozen_selection_identity")
            certificates.append({"seed": seed, "certified": certificate["certified_policy_names"], "selected": chosen})
            run_frames = [cert_frame]
            artifact_hashes = {"models.joblib": model_hash, "policy_certificate.json": sha(dest/"policy_certificate.json")}
            for domain in ("nominal", "joint_shift", "out_of_bounds"):
                data = data_by_stage["test_"+domain]
                tested_parents += len(data["episode_seed"])
                extra = reproduce_predictions(models, data, config, check, f"run_{seed}:test_{domain}")
                frame = pd.read_csv(dest/f"outcomes_{domain}.csv")
                near_contact_rows += audit_outcomes(frame, data, extra, config, check, f"run_{seed}:test_{domain}")
                run_frames.append(frame); all_test_frames.append(frame)
                artifact_hashes[f"test_{domain}.npz"] = sha(dest/f"test_{domain}.npz")
                artifact_hashes[f"outcomes_{domain}.csv"] = sha(dest/f"outcomes_{domain}.csv")
                if chosen is not None:
                    selected = frame[frame.policy == chosen].copy()
                    selected["selected_candidate"] = chosen; selected["policy"] = "registered_selection"
                    selection_expected.append(selected)
            computed_summary = metrics(pd.concat(run_frames, ignore_index=True))
            compare_frame(pd.read_csv(dest/"summary.csv"), computed_summary, ["seed", "split", "domain", "policy"], check, f"run_{seed}:summary")
            all_run_metrics.append(computed_summary)
            audits = read_json(dest/"independent_runtime_audit.json")
            traces = read_json(dest/"audited_traces.json")
            expected_audits = sum(min(config["audit_test_parents_per_domain_per_run"], config["counts"]["stress"] if d == "out_of_bounds" else config["counts"]["test_per_domain"])*len(config["policies"]) for d in ("nominal", "joint_shift", "out_of_bounds"))
            check.require(len(audits) == len(traces) == complete["audit_count"] == expected_audits, f"run_{seed}:independent_audit_sample_count")
            check.require(all(a["passed"] and a["minimum_absolute_error_m"] <= 1e-8 and a["first_violation_absolute_error_s"] <= 1e-7 for a in audits), f"run_{seed}:stored_independent_geometry_audits")
            trace_rows = pd.concat(run_frames[1:], ignore_index=True).set_index(["parent", "policy"])
            for record in traces:
                events = record["trace"]
                used = {r["capture_id"] for r in events if r["capture_id"] is not None}
                row = trace_rows.loc[(record["parent"], record["policy"])]
                check.require(len(used) == row.observations_used and used == set(record["distinct_used_capture_ids"]), f"run_{seed}:trace_unique_packets")
                check.require(len(events) == row.guard_checks, f"run_{seed}:trace_check_count")
                check.require(all(r["capture_id"] is None or r["captured_at"] <= r["available_at"] <= r["at"]+1e-12 for r in events), f"run_{seed}:trace_causal_arrival")
            report["runs"].append({"seed": seed, "selected_policy": chosen, "certified_policies": certificate["certified_policy_names"],
                                   "parent_counts": {k: len(v["episode_seed"]) for k, v in data_by_stage.items()},
                                   "independent_geometry_audits": len(audits), "artifact_sha256": artifact_hashes})
        except Exception as exc:
            check.require(False, f"run_{seed}:verification_exception", f"{type(exc).__name__}: {exc}")
    if all_test_frames and len(report["runs"]) == len(config["seeds"]):
        raw = pd.concat(all_test_frames, ignore_index=True)
        computed_by_run = pd.concat(all_run_metrics, ignore_index=True)
        compare_frame(pd.read_csv(results/"metrics_by_run.csv"), computed_by_run, ["seed", "split", "domain", "policy"], check, "aggregate:metrics_by_run")
        pooled = raw.copy(); pooled["seed"] = 0
        compare_frame(pd.read_csv(results/"pooled_metrics.csv"), metrics(pooled), ["seed", "split", "domain", "policy"], check, "aggregate:pooled_metrics")
        case_rows = []
        for (domain, policy, case), g in raw.groupby(["domain", "policy", "case"]):
            ex, bad = truth_column(g.started), truth_column(g.failed)
            case_rows.append({"domain": domain, "policy": policy, "case": config["case_names"][int(case)],
                              "n": len(g), "n_started": int(ex.sum()), "n_failed": int(bad.sum()), "n_failed_started": int((ex & bad).sum()),
                              "failure_started": float((bad & ex).sum()/ex.sum()) if ex.any() else np.nan,
                              "completed": float((g.outcome == "completed").mean()), "safe_abort": float((g.outcome == "safe_abort").mean()),
                              "deferred": float((g.outcome == "deferred").mean()), "loss": float(g.loss.mean())})
        compare_frame(pd.read_csv(results/"case_metrics.csv"), pd.DataFrame(case_rows), ["domain", "policy", "case"], check, "aggregate:case_metrics")
        check.require(read_json(results/"certificates_summary.json") == certificates, "aggregate:certificate_summary")
        selected_path = results/"registered_selection_outcomes.csv"
        if selection_expected:
            expected = pd.concat(selection_expected, ignore_index=True)
            compare_frame(pd.read_csv(selected_path), expected, ["seed", "split", "parent", "policy"], check, "aggregate:registered_selection")
            compare_frame(pd.read_csv(results/"registered_selection_by_run.csv"), metrics(expected), ["seed", "split", "domain", "policy"], check, "aggregate:registered_selection_by_run")
            expected["seed"] = 0
            compare_frame(pd.read_csv(results/"registered_selection_pooled.csv"), metrics(expected), ["seed", "split", "domain", "policy"], check, "aggregate:registered_selection_pooled")
        else:
            check.require(not selected_path.exists(), "aggregate:no_uncertified_selection_output")
        comparisons = pd.read_csv(results/"paired_comparisons.csv")
        for _, rec in comparisons.iterrows():
            subset = raw[raw.domain == rec.domain].copy()
            if rec.metric == "completed":
                subset["completed"] = (subset.outcome == "completed").astype(float)
            pivot = subset.pivot(index=["seed", "parent"], columns="policy", values=rec.metric)
            difference = float((pivot[rec.left].astype(float)-pivot[rec.right].astype(float)).mean())
            check.close(rec.difference, difference, "aggregate:paired_difference")
            check.require(np.isfinite(rec.ci95_low) and np.isfinite(rec.ci95_high) and rec.ci95_low <= rec.ci95_high, "aggregate:bootstrap_interval_order")
    report.update(complete=len(report["runs"]) == len(config["seeds"]),
                  status="PASS" if not check.failures and len(report["runs"]) == len(config["seeds"]) else "FAIL_OR_INCOMPLETE",
                  checks=check.count, failures=check.failures,
                  unique_parent_episodes=len(all_ids), test_parent_episodes=tested_parents,
                  near_contact_outcome_rows=near_contact_rows,
                  maximum_absolute_numeric_error=max(check.max_errors.values(), default=0.),
                  numerical_error_by_check=check.max_errors)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", "--output", dest="results", type=Path, default=ROOT/"results/locked_v08")
    parser.add_argument("--write-report", type=Path)
    args = parser.parse_args()
    report = verify(args.results.resolve())
    text = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.write_report is not None:
        args.write_report.parent.mkdir(parents=True, exist_ok=True)
        args.write_report.write_text(text)
    print(text, end="")
    raise SystemExit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
