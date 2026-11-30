"""Registered paired control study with causal and full-lease fallback audits."""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))

import numpy as np
from actuator_study_protocol import seed_for, roster_rows, ROSTER_SIZE
from run_priority_g2 import task_dwell, support_audit
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory, retreat_robot, continuous_clearance
from workcell_r_v12.global_viability import CFG, ENVELOPE, HOME
from workcell_r_v12.global_viability_episode import score
from workcell_r_v12.priority_control import coupled, run_controller as baseline
from workcell_r_v12.continuation_control import run_controller as candidate

VERSION = "causal-brake-resume-v1"
PROTOCOL = "experiments/CONTINUATION_CONTROL_PROTOCOL.md"
DOMAINS = ("nominal", "joint_shift", "out_of_bounds")
ARMS = ("rolling_joint", "brake_resume")
NAMESPACE = {"smoke":1840, "pilot":1841, "formal":1842}
SIZES = {"smoke":(1,1,1), "pilot":(8,8,4), "formal":(200,200,0)}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write("\n")


def git(*args):
    return subprocess.check_output(
        ["git", "-c", "safe.directory="+ROOT.as_posix(), *args],
        cwd=ROOT, text=True).strip()


def sources():
    files = [ROOT/PROTOCOL, Path(__file__), ROOT/"experiments/run_priority_g2.py",
             ROOT/"experiments/actuator_study_protocol.py",
             ROOT/"experiments/verify_continuation_control.py",
             ROOT/"configs/frozen_v12_global_g2.json", ROOT/"requirements.txt"]
    for version in ("v08", "v10", "v12"):
        files += sorted((ROOT/f"src/workcell_r_{version}").glob("*.py"))
    files.append(ROOT/"src/workcell_r_v12/tests/test_continuation_control.py")
    return {p.relative_to(ROOT).as_posix():
            hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in files}


def lineup(phase):
    return [(d, seed_for(NAMESPACE[phase], j, i))
            for j,d in enumerate(DOMAINS) for i in range(SIZES[phase][j])]


def historical_audit():
    observed = {int(p["seed"]) for phase in ROSTER_SIZE for p in roster_rows(phase)}
    for path in (ROOT/"baselines/v0.12_g2_extended/results").rglob("*.csv"):
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                for key in ("parent", "seed"):
                    value = row.get(key, "")
                    if value.isdigit():
                        observed.add(int(value))
    storage = ROOT.parent
    for worktree in storage.iterdir():
        folder = worktree/"experiment_runs"
        if folder.is_dir() and worktree != ROOT:
            for path in folder.rglob("*.json.gz"):
                stem = path.name.removesuffix(".json.gz")
                if stem.isdigit():
                    observed.add(int(stem))
    reserved_namespaces = [1450,1451,*range(1600,1611),1720,*range(1830,1834)]
    reserved = {seed_for(ns,j,i) for ns in reserved_namespaces
                for j in range(3) for i in range(200)}
    new = [s for phase in NAMESPACE for _,s in lineup(phase)]
    if len(new) != len(set(new)) or set(new) & (observed|reserved):
        raise ValueError("Parent identity collision")
    return dict(new_reserved_parents=len(new), observed_ids_checked=len(observed),
                other_reserved_ids_checked=len(reserved), collisions=0,
                namespaces=NAMESPACE, reserved_namespaces=reserved_namespaces)


def from_record(obj):
    return PiecewiseTrajectory(**{k:np.asarray(v,dtype=float) for k,v in obj.items()})


def lease_audit(record, obstacle):
    checks = violations = 0
    minimum = None
    for row in record["trace"]:
        if not row["permitted"]:
            continue
        plan = from_record(record["paths"][row["path"]])
        for delay, amax in ENVELOPE.actuator_models:
            applied = min(CFG.horizon, row["deadline"]+delay)
            backup, home = retreat_robot(plan, applied, horizon=CFG.horizon,
                                          home_z=HOME, amax=amax, vmax=CFG.backup_speed)
            end = max(home, row["t"]+1e-8)
            clearance = continuous_clearance(backup, obstacle, row["t"], end, radius=CFG.radius)
            checks += 1
            violations += int(clearance["failed"])
            val = clearance["minimum_margin"]
            minimum = val if minimum is None else min(minimum, val)
    return dict(paths_checked=checks, realized_violations=violations,
                minimum_realized_margin=minimum)


def one(item):
    domain, seed = item
    episode = generate_episode(seed, domain, with_labels=False)
    start = float(episode.query_starts[0])+CFG.planning_budget_s
    rows = []
    for arm in ARMS:
        observations = episode.observations_for_action(0)
        if arm == ARMS[0]:
            record, plan = baseline(observations, start, float(episode.dwell), coupled, "rolling")
        else:
            record, plan = candidate(observations, start, float(episode.dwell))
        # All truth use is below the controller call.
        actual_models = []
        for delay, amax in ENVELOPE.actuator_models:
            trial = dict(record)
            score(trial, plan, episode.obstacle, (delay, amax))
            actual_models.append(dict(delay=delay, amax=amax, outcome=trial["outcome"],
                                      minimum_clearance_margin=trial["minimum_clearance_margin"]))
        score(record, plan, episode.obstacle, (0.10,4.0) if domain=="out_of_bounds" else (0.04,8.0))
        record.update(parent=str(seed), domain=domain, arm=arm, dwell=float(episode.dwell),
                      all_actual_models=actual_models, full_dwell=task_dwell(plan),
                      terminal_home=plan.position(CFG.horizon).tolist(),
                      brake_hold_permissions=record.get("brake_hold_permissions",0),
                      task_replans=record.get("task_replans",0))
        if record["outcome"]=="completed":
            if record["full_dwell"]+1e-8 < record["dwell"] or record["task_finished_at"]>5:
                raise AssertionError("Incomplete dwell or late completion")
            if np.linalg.norm(plan.position(5)-[0,0,HOME])>1e-8 or np.linalg.norm(plan.state(5)[1])>1e-8:
                raise AssertionError("Missing rest at home")
        if arm==ARMS[1]:
            record["lease_audit"] = lease_audit(record, episode.obstacle)
        else:
            record["lease_audit"] = None
        rows.append(record)
    return dict(domain=domain,parent=str(seed),rows=rows,
                support_audit=support_audit(episode,start))


def aggregate(rows):
    if not rows:
        return None
    traces = [t for r in rows for t in r["trace"]]
    counts = Counter(r["outcome"] for r in rows)
    times = [t["wall_ms"] for t in traces]
    started = sum(r["started"] for r in rows)
    return dict(parents=len(rows), started=started,
        **{k:counts[k] for k in ("completed","failed","safe_abort","deferred")},
        completion_rate=counts["completed"]/len(rows),
        failure_rate=counts["failed"]/len(rows),
        started_failure_rate=counts["failed"]/started if started else None,
        full_catalog_bad=sum(t["permitted"] and t["models"]!=4 for t in traces),
        invalid_or_changed_releases=sum(t["permitted"] and
            (not t["fresh_valid"] or t["new_epoch"]) for t in traces),
        future=sum(t["available"] is not None and t["available"]>t["t"]+1e-10 for t in traces)
             +sum(t["latest_release_available"] is not None and
                  t["latest_release_available"]>t["t"]+0.02+1e-10 for t in traces),
        all_model_failures=sum(m["outcome"]=="failed" for r in rows for m in r["all_actual_models"]),
        lease_paths_checked=sum((r["lease_audit"] or {}).get("paths_checked",0) for r in rows),
        lease_realized_violations=sum((r["lease_audit"] or {}).get("realized_violations",0) for r in rows),
        guards=sum(t["planning_calls"] for t in traces),
        observations=sum(max((t["packet_count"] for t in r["trace"]),default=0) for r in rows),
        permits=sum(t["permitted"] for t in traces),
        brake_hold_permissions=sum(r["brake_hold_permissions"] for r in rows),
        task_replans=sum(r["task_replans"] for r in rows),
        wall_ms=dict(zip(("p50","p95","p99"),np.percentile(times,[50,95,99]).tolist())),
        maximum_ms=max(times), over20=sum(t>20 for t in times),
        selector=dict(calls=0,p50_ms=None,p95_ms=None,p99_ms=None,deadline_misses=0),
        fallback_reasons=dict(Counter((t.get("last_guard") or t["reason"])
                                      for t in traces if "fallback" in t)))


def run_phase(out, phase, workers, lock):
    target = out/phase
    target.mkdir()
    pairs = lineup(phase)
    write(target/"parents.json", [dict(domain=d,parent=str(s)) for d,s in pairs])
    parents = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for record in pool.map(one, pairs):
            with gzip.open(target/(record["parent"]+".json.gz"),"xt",encoding="utf8") as f:
                json.dump(record,f,separators=(",",":"),allow_nan=False)
            parents.append(record)
            print(phase, record["domain"], record["parent"],
                  [(r["arm"],r["outcome"],r["brake_hold_permissions"]) for r in record["rows"]],flush=True)
    rows = [r for p in parents for r in p["rows"]]
    result = dict(independent_parents=len(parents),
                  known={a:aggregate([r for r in rows if r["arm"]==a and r["domain"]!="out_of_bounds"]) for a in ARMS},
                  out_of_bounds={a:aggregate([r for r in rows if r["arm"]==a and r["domain"]=="out_of_bounds"]) for a in ARMS},
                  support_points=sum(p["support_audit"]["checked"] for p in parents),
                  support_violations=sum(p["support_audit"]["violations"] for p in parents),
                  known_support_violations=sum(p["support_audit"]["violations"] for p in parents if p["domain"]!="out_of_bounds"),
                  out_of_bounds_support_violations=sum(p["support_audit"]["violations"] for p in parents if p["domain"]=="out_of_bounds"))
    if sources()!=lock:
        raise RuntimeError("Registered source changed during execution")
    write(target/"summary.json",result)
    return result


def gate(summary):
    arm = summary["known"]["brake_resume"]
    keys = ("failed","future","full_catalog_bad","invalid_or_changed_releases",
            "all_model_failures","lease_realized_violations")
    return bool(arm["completed"]>=1 and all(arm[k]==0 for k in keys)
                and summary["known_support_violations"]==0)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("--workers",type=int,default=2)
    args=parser.parse_args()
    if args.workers not in (1,2):
        raise ValueError("Registered maximum is two workers")
    if git("diff","HEAD","--") or git("ls-files","--others","--exclude-standard"):
        raise ValueError("Commit registered source before execution")
    lock=sources()
    registration=dict(version=VERSION,head=git("rev-parse","HEAD"),source_sha256=lock,
                      seed_audit=historical_audit(),host=sys.version,
                      scope="synthetic development under modeled timing; measured time diagnostic",
                      workers=args.workers,started_unix=time.time())
    args.out.mkdir(parents=True,exist_ok=False)
    write(args.out/"registration.json",registration)
    smoke=run_phase(args.out,"smoke",args.workers,lock)
    pilot=run_phase(args.out,"pilot",args.workers,lock)
    from verify_continuation_control import validate
    independent=validate(args.out,phases=("smoke","pilot"))
    write(args.out/"independent.json",independent)
    eligible=gate(pilot)
    formal=run_phase(args.out,"formal",args.workers,lock) if eligible else None
    formal_independent=None
    if formal is not None:
        formal_independent=validate(args.out,phases=("smoke","pilot","formal"))
        write(args.out/"formal-independent.json",formal_independent)
    write(args.out/"receipt.json",dict(version=VERSION,registration_head=registration["head"],
          source_locked=sources()==lock,seed_audit=registration["seed_audit"],
          smoke=smoke,pilot=pilot,independent=independent,eligible=eligible,formal=formal,
          formal_independent=formal_independent,
          real_time_qualified=False,physical_certified=False,finished_unix=time.time()))
    print("TERMINAL",json.dumps(dict(eligible=eligible,formal_ran=formal is not None,
          known=pilot["known"])),flush=True)

if __name__=="__main__":
    main()
