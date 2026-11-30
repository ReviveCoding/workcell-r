"""Preselected paired cache and actual CPU-time tests; not hardware tests."""
from __future__ import annotations
import os
for _k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ.setdefault(_k,"1")
import argparse
from dataclasses import replace
import gzip
import json
from pathlib import Path
import platform
import time
import joblib
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from . import study
from .selection import timed_choice

POLICIES=["legacy_robust_wait_retry","schedule_retry","schedule_catalog","schedule_wide","learned_hgb","learned_gp"]
COMPARE=("outcome","started","failed","minimum_margin","first_violation","actual_start",
         "abort_at","applied_at","returned_home_at","task_end","attempts","retries","guard_checks","observations_used")

def equal(first,second):
    if any(first.get(k)!=second.get(k) for k in COMPARE):return False
    return all(np.array_equal(getattr(first["robot_trajectory"],k),getattr(second["robot_trajectory"],k))
               for k in ("knots","positions","velocities","accelerations"))

def run(main,out,per_domain=30,cache_per_domain=8,cache_repeats=2):
    main=Path(main);out=Path(out)
    p=json.loads((main/"protocol.json").read_text());study.check_sources(p)
    if not json.loads((main/"completion.json").read_text())["complete"]:raise RuntimeError("Complete main study first")
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise RuntimeError("Preserve prior runtime output")
    run_id=p["config"]["runs"][0];folder=main/f"run_{run_id}"
    ids={}
    for d in ("nominal","joint_shift","out_of_bounds"):
        with np.load(folder/f"test_{d}.npz") as x:ids[d]=[int(v) for v in x["parent"][:per_domain]]
        if len(ids[d])!=per_domain:raise ValueError("Not enough preselected parents")
    protocol={"version":"0.10-runtime","parent_selection":"first NPZ identities, before reading outcome tables",
       "parents":ids,"policies":POLICIES,"registered_unix":time.time(),"main_protocol_sha256":study.sha(main/"protocol.json"),
       "cache_parent_count_per_domain":cache_per_domain,"cache_repeats":cache_repeats,
       "cache_arms":["schedule_catalog","schedule_wide"],
       "order":"alternate cache on/off order and rotate policy order by parent; no competing project compute intentionally started",
       "scope":"shared-host measured CPU plus synthetic plant, modeled independent watchdog; no hardware interrupt or population certificate",
       "source_sha256":study.sha(Path(__file__)),"python":platform.python_version()}
    study.write(out/"protocol.json",protocol)
    model=joblib.load(folder/"selectors.joblib")
    previous=pd.read_csv(folder/"test_outcomes.csv").set_index(["parent","policy"])
    cache_rows=[];cache_checks=[]
    # Measure the same algorithm with/without cache on paired deterministic clocks.
    for d,parents in ids.items():
        for ordinal,parent in enumerate(parents[:cache_per_domain]):
            e=generate_episode(parent,d,with_labels=False)
            for arm in protocol["cache_arms"]:
                for rep in range(cache_repeats):
                    pair={}
                    for enabled in ([False,True] if (ordinal+rep)%2==0 else [True,False]):
                        tic=time.perf_counter();r,cfg=study.evaluate(e,arm,cache=enabled);elapsed=time.perf_counter()-tic
                        pair[enabled]=r
                        cache_rows.append({"parent":parent,"domain":d,"policy":arm,"repeat":rep,"cache":enabled,
                            "episode_wall_s":elapsed,"decision_total_s":sum(r["compute_times_s"]),
                            "decisions":len(r["trace"]),"decision_p95_s":float(np.quantile(r["compute_times_s"],.95)),
                            "overruns":r["measured_over_budget_events"],"completed":r["outcome"]=="completed",
                            "cache_counts":json.dumps(r.get("state_cache_counts",{}),sort_keys=True)})
                    if not equal(pair[False],pair[True]):raise AssertionError("Caching changed behavior")
                    cache_checks.append({"parent":parent,"policy":arm,"repeat":rep,"exact_behavior":True})
    pd.DataFrame(cache_rows).to_csv(out/"cache_timings.csv",index=False)
    study.write(out/"cache_checks.json",{"passed":True,"pairs":cache_checks})
    rows=[];decisions=[];checks=[]
    with gzip.open(out/"runtime_traces.jsonl.gz","wt") as trace_file:
        for d,parents in ids.items():
            for ordinal,parent in enumerate(parents):
                e=generate_episode(parent,d,with_labels=False)
                order=POLICIES[ordinal%len(POLICIES):]+POLICIES[:ordinal%len(POLICIES)]
                for policy in order:
                    arm=policy;selector_s=0.;selector_watchdog=False
                    if policy.startswith("learned_"):
                        choice,info=timed_choice(model,e.pre_features,policy.removeprefix("learned_"),
                                                 budget_s=.02,enforce_budget=True)
                        selector_s=info["measured_selector_seconds"];selector_watchdog=info["selector_watchdog_triggered"]
                        arm="defer" if choice==len(model.arms) else model.arms[choice]
                    if arm=="defer":r=study.deferred(e);cfg=None
                    else:
                        r,cfg=study.evaluate(e,arm,enforce=True,record=True)
                        replay,_=study.evaluate(e,arm,enforce=True,record=True,compute_times=r["compute_times_s"])
                        if not equal(r,replay) or r["compute_watchdogs"]!=replay["compute_watchdogs"]:
                            raise AssertionError("Measured decision replay changed path")
                        checks.append({"parent":parent,"policy":policy,"decisions":len(r["trace"]),"exact_replay":True,
                                       **study.audit(e,r,cfg,arm)})
                        for t in r["trace"]:decisions.append({"parent":parent,"policy":policy,"arm":arm,"domain":d,
                            "stage":t["stage"],"seconds":t["compute_s"],"watchdog":t["watchdog_triggered"]})
                        trace_file.write(json.dumps(study.plain(study.retain_record(e,r,cfg,arm,["runtime"])),
                                                   separators=(",",":"),allow_nan=False)+"\n")
                    rw=study.row(e,r,policy,run_id,"measured_runtime")
                    ref=previous.loc[(parent,policy)]
                    rw.update(selected_configuration=arm,selector_seconds=selector_s,selector_watchdog_triggered=selector_watchdog,
                              conditional_completed=bool(ref.completed),conditional_failed=bool(ref.failed),conditional_loss=float(ref.loss))
                    rows.append(rw)
    df=pd.DataFrame(rows);df.to_csv(out/"runtime_outcomes.csv",index=False)
    dt=pd.DataFrame(decisions);dt.to_csv(out/"decision_times.csv",index=False)
    summary=[]
    for (domain,policy),g in df.groupby(["domain","policy"]):
        summary.append({"domain":domain,"policy":policy,"n":len(g),"completed":int(g.completed.sum()),
                        "failed":int(g.failed.sum()),"started":int(g.started.sum()),"loss":g.loss.mean(),
                        "conditional_completed":int(g.conditional_completed.sum()),"conditional_failed":int(g.conditional_failed.sum()),
                        "watchdogs":int(g.compute_watchdogs.sum()),"selector_watchdogs":int(g.selector_watchdog_triggered.sum())})
    pd.DataFrame(summary).to_csv(out/"paired_summary.csv",index=False)
    study.write(out/"replay_checks.json",{"passed":True,"checks":checks})
    study.write(out/"completion.json",{"complete":True,"parents":sum(map(len,ids.values())),"policy_rows":len(rows),
       "physical_simulations":len(checks),"decision_calls":len(dt),"watchdogs":int(dt.watchdog.sum()),
       "cache_pairs_verified":len(cache_checks),"real_hardware":False,
       "files":{p.name:study.sha(p) for p in out.iterdir() if p.is_file()}})
    return summary

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--main",required=True);a.add_argument("--out",required=True)
    a.add_argument("--per-domain",type=int,default=30);x=a.parse_args();run(x.main,x.out,x.per_domain)
