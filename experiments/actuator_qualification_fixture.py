"""Track B software verification using synthetic measurements and independent mock authority records."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v12 import actuator_qualification as aq
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.actuator_episode import (
    FIXTURE_ENVELOPE as ENVELOPE, FIXTURE_SUPPORT as SUPPORT,
    fixture_mock_authority as mock_authority, fixture_mock_runtime_evidence as mock_runtime_evidence,
)
from workcell_r_v12.contracts import EvidenceContext, PermitLease
from workcell_r_v12.margin_attribution import retained_packets, shadow_state
from workcell_r_v12.specialty import BrakeMeasurement, training_arrays
from workcell_r_v12.supervisor import evaluate, plan_hash

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ("F0_global_reference", "FEXP_expanded_library")


def measurements():
    rng = np.random.default_rng(43712)
    splits = {k: [] for k in ("train", "calibration", "test")}
    for device in range(40):
        stage = "train" if device < 12 else "calibration" if device < 32 else "test"
        bias = rng.normal(0, .002)
        for session in range(2):
            sid = f"mock-{device}-{session}"
            for i in range(8):
                t = 2.*i
                load, temp, speed = rng.uniform([.4, 20., .4], [3.2, 45., 1.5])
                delay = .035 + .006*load + .001*i + bias + rng.uniform(0, .002)
                decel = 8.8 - .6*load - .07*i - .025*(temp-20) + rng.normal(0, .1)
                onset = t + delay
                end = onset + speed/decel
                stop = BrakeMeasurement(sid, sid, f"{sid}-{i}", t, onset, end, end+.01,
                                        float(load), float(temp), float(speed), 0., float(i),
                                        "synthetic-stop-generator", "synthetic_fixture")
                samples = tuple(aq.TrajectorySample(float(z),
                    float(speed*(z-t)-.5*decel*(z-onset)**2),
                    float(max(0., speed-decel*(z-onset)))) for z in np.linspace(onset, end, 16))
                splits[stage].append(aq.ActuatorMeasurement(stop, f"mock-{device}", t+delay/2, t+.8*delay,
                    0., float(speed), 24., None if i == 0 else 2., "RETREAT", samples,
                    "fixture-cal", "axis-z", "fixture-clock", "fixture-clock", "OK"))
    return splits


def model_metrics():
    splits = measurements()
    counts = aq.validate_measurements(splits, max_gap_s=.025)
    arrays = {k: training_arrays([r.stop for r in rows]) for k, rows in splits.items()}
    owners = {r.stop.sample_id: r for rows in splits.values() for r in rows}
    xc, yc, cal_ids, _ = arrays["calibration"]
    xt, yt, test_ids, _ = arrays["test"]
    cal_devices = np.array([owners[i].device_id for i in cal_ids])
    sessions = np.array([owners[i].stop.session_id for i in test_ids])
    ncal = len(set(cal_devices))
    rank = math.ceil(.95*(ncal+1))
    out = {}
    for name in ("last_valid", "ewma", "condition_ridge", "history_ridge"):
        if name in ("last_valid", "ewma"):
            ix = [7, 10] if name == "last_valid" else [8, 11]
            def predict(x):
                return x[:, ix]
        else:
            ix = [0, 1, 2] if name == "condition_ridge" else list(range(xt.shape[1]))
            model = make_pipeline(StandardScaler(), Ridge(alpha=1.))
            model.fit(arrays["train"][0][:, ix], arrays["train"][1])
            def predict(x):
                return model.predict(x[:, ix])
        cp = predict(xc)
        residual = (yc-cp) * [1., -1.]
        maxima = np.array([residual[cal_devices == d].max(axis=0) for d in sorted(set(cal_devices))])
        width = np.maximum(0., np.sort(maxima, axis=0)[rank-1])
        start = perf_counter()
        pred = predict(xt)
        upper, lower = pred[:,0]+width[0], pred[:,1]-width[1]
        runtime = perf_counter()-start
        ok = np.column_stack((yt[:,0]<=upper, yt[:,1]>=lower))
        session_ok = np.array([ok[sessions == s].all(axis=0) for s in sorted(set(sessions))])
        metrics = {}
        for j, unit in enumerate(("delay_s", "deceleration_m_s2")):
            metrics[unit] = dict(mae=float(abs(pred[:,j]-yt[:,j]).mean()),
                                 one_sided_coverage=float(ok[:,j].mean()),
                                 width_from_point=float(width[j]), session_coverage=float(session_ok[:,j].mean()))
        test = splits["test"]
        out[name] = dict(metrics=metrics, status="STATISTICAL_ONLY", evidence_status=aq.FIXTURE, physically_authorized=False,
                         joint_session_coverage=float(session_ok.all(axis=1).mean()),
                         prediction_and_bound_runtime_s=runtime, commands=len(test),
                         out_of_support_rate=sum(not SUPPORT.contains(r.condition) for r in test)/len(test),
                         missing_required_rate=0., missing_optional_electrical_rate=sum(
                             r.voltage_v is None or r.current_a is None for r in test)/len(test),
                         missing_history_rate=float((xt[:,5]==0).mean()))
    return dict(counts=counts, split={k:dict(devices=len({r.device_id for r in rows}),
                sessions=len({r.stop.session_id for r in rows}), commands=len(rows)) for k, rows in splits.items()},
                method="disjoint devices and sessions; causal arrived history; one-sided device-max rank 20/20",
                measured_target="mean deceleration over stop; physical lower bound requires independent evidence",
                models=out)


def diagnose_record(r):
    fast, partial, expired, registry = mock_authority()
    cfg = formal.config(r["domain"], expanded=r["policy"]==POLICIES[1])
    events = [e for e in r["events"] if "first_monitor_reject" in e["roles"]]
    if len(events) != 1 or events[0]["stage"] != "monitor" or events[0]["decision"]["reason"] != "clearance_bound":
        raise ValueError("Unexpected frozen rejection")
    e = events[0]
    plan = PiecewiseTrajectory(**e["plan"])
    now = e["at"]
    if plan_hash(plan) != e["plan_hash"]:
        raise ValueError("Replay candidate mismatch")
    state = shadow_state(retained_packets(e), now, cfg, ())
    velocity = float(np.linalg.norm(plan.state(now)[1]))
    session = f"replay-{r['domain']}-{r['parent']}-{r['policy']}"
    binding = aq.ActuatorCommandBinding("mock-plant", session, f"{session}/first-monitor")
    evidence = mock_runtime_evidence(binding, fast.digest, observed_at=now, speed_m_s=velocity)
    ctx = EvidenceContext(state, "synthetic-map", "synthetic-axis", "sim-clock", 5., ENVELOPE.digest,
                          active_actuator_command=binding)
    statistical = aq.StatisticalActuatorEstimate(.04, 8., .04, 8., "mock-statistical")
    cases = {"global": (None, evidence), "fast": (fast, evidence),
             "partial": (partial, replace(evidence, attestation_digest=partial.digest)),
             "statistical": (statistical, evidence),
             "expired": (expired, replace(evidence, attestation_digest=expired.digest)),
             "out_of_support": (fast, replace(evidence, condition=replace(evidence.condition, load_kg=100.))),
             "mismatch": (fast, replace(evidence, calibration_family="other"))}
    results = {}
    for name, (att, ev) in cases.items():
        verdict = evaluate(replace(ctx, actuator_evidence=ev), plan, now, cfg, ENVELOPE,
                           qualification=att, trust=registry, fixture=True)
        q = verdict.actuator_decision
        results[name] = (isinstance(verdict, PermitLease), q.status.value, q.models)
    return r["policy"], r["parent"], results


def diagnosis(replay, workers):
    from concurrent.futures import ProcessPoolExecutor
    from analyze_margin_rejections import read_verified_replay
    reference = json.loads((ROOT/"experiments/receipts/g2-known-margin-attribution-v1.json").read_text())
    if hashlib.sha256(replay.read_bytes()).hexdigest() != reference["replay_sha256"]:
        raise ValueError("Replay SHA-256 mismatch")
    records = read_verified_replay(replay)
    counts = {p:{} for p in POLICIES}
    totals = Counter()
    with (nullcontext() if workers == 1 else ProcessPoolExecutor(workers)) as pool:
        run_map = map if pool is None else pool.map
        for policy, _, result in run_map(diagnose_record, records):
            for name, (allowed, status, models) in result.items():
                expected = {"global":"UNQUALIFIED", "fast":"QUALIFIED", "partial":"QUALIFIED",
                            "expired":"EXPIRED", "statistical":"STATISTICAL_ONLY",
                            "mismatch":"PROVENANCE_MISMATCH", "out_of_support":"OUT_OF_SUPPORT"}[name]
                expected_models = {"fast":((.04,8.),), "partial":((.06,6.),)}.get(name, formal.CATALOG)
                if status != expected or models != expected_models or (models == formal.CATALOG and allowed):
                    raise ValueError(f"Diagnostic mismatch: {policy}, {name}, {status}, {models}, {allowed}")
                totals[name] += int(models == formal.CATALOG)
                counts[policy][name] = counts[policy].get(name, 0) + int(allowed)
    if ([counts[p]["fast"] for p in POLICIES] != [122,126]
            or [counts[p]["partial"] for p in POLICIES] != [44,49]):
        raise ValueError(f"Frozen first-monitor count mismatch: {counts}")
    return dict(independent_parents=400, decisions_per_case=800, first_monitor_pass=counts,
                global_catalog_fallback_counts=dict(totals), replay_sha256=reference["replay_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--replay", type=Path, default=ROOT/"experiment_runs/margin-attribution/known-replay.jsonl")
    parser.add_argument("--workers", default=5, type=int)
    args = parser.parse_args()
    result = dict(status=aq.FIXTURE, qualification_status="BLOCKED_REAL_ACTUATOR_EVIDENCE",
                  real_devices=0, real_sessions=0, physical_authorizations=0,
                  statistics=model_metrics(), diagnostic=diagnosis(args.replay, args.workers))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(result["diagnostic"], indent=2))
