"""Targeted old-failure regressions and new paired query-content diagnostics.

Old failures are development regression cases, never fresh test evidence.
New query parents have a separate namespace and are not release certification.
"""
from __future__ import annotations
import os
for _k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ.setdefault(_k,"1")
import argparse
from dataclasses import replace
import gzip
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from .controller import evaluate_episode
from . import study
from .runtime_study import equal

def run(out,query_per_domain=20):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise RuntimeError("Preserve prior diagnostic outputs")
    old_path=study.ROOT.parent/"workcell_r_v09/results/locked_v09/test_outcomes.csv"
    old=pd.read_csv(old_path)
    cmp=old.pivot(index="parent",columns="policy",values="completed")
    lost=cmp.index[cmp["wait_forecast"] & ~cmp["wait_slow"]]
    info=old.drop_duplicates("parent").set_index("parent")
    lost=[int(p) for p in lost if info.loc[p,"domain"] in ("nominal","joint_shift")]
    remaining=old[(old.policy=="robust_wait_retry") & old.failed]
    ids=sorted(set(lost)|set(map(int,remaining.parent)))
    protocol={"registered_unix":time.time(),"version":"0.10-targeted-and-content",
        "source_sha256":study.sha(Path(__file__)),"policy_sources":study.sources(),
        "baseline_outcomes_sha256":study.sha(old_path),"targeted_parent_ids":ids,
        "targeted_scope":"explicit reuse of previously analyzed v09 failures/lost completions; development regression only",
        "query_namespace":[20261126,1011],"query_parents_per_domain":query_per_domain,
        "query_controllers":["schedule_retry","schedule_wide"],
        "query_variants":["reuse_immediate","fresh","fresh_content_hidden","free_delay_matched_reuse"],
        "query_scope":"same-start paid hidden-content control; common stream retained; no real detector or camera trial",
        "no_policy_retuning":True}
    study.write(out/"protocol.json",protocol)
    rows=[];checks=[]
    with gzip.open(out/"targeted_traces.jsonl.gz","wt") as dest:
        for parent in ids:
            d=info.loc[parent,"domain"];e=generate_episode(parent,d,with_labels=False)
            for arm in ("legacy_wait_retry","legacy_robust_wait_retry","schedule_retry","schedule_catalog","schedule_wide"):
                r,cfg=study.evaluate(e,arm,record=True)
                rows.append(study.row(e,r,arm,0,"targeted_development"))
                checks.append({"parent":parent,"policy":arm,**study.audit(e,r,cfg,arm)})
                dest.write(json.dumps(study.plain(study.retain_record(e,r,cfg,arm,["targeted_development"])),separators=(",",":"))+"\n")
    pd.DataFrame(rows).to_csv(out/"targeted_rows.csv",index=False)
    qrows=[];qchecks=[]
    for domain in ("nominal","joint_shift","out_of_bounds"):
        stage_id={"nominal":31,"joint_shift":32,"out_of_bounds":33}[domain]
        for i in range(query_per_domain):
            parent=study.parent_seed(3101,stage_id,i,protocol["query_namespace"])
            e=generate_episode(parent,domain,with_labels=False)
            for arm in protocol["query_controllers"]:
                cfg=study.make_config(domain,arm);results={}
                for name,bank_id,start_id,charge in [
                    ("reuse_immediate",0,0,0.),("fresh",2,2,.3),
                    ("fresh_content_hidden",0,2,.3),("free_delay_matched_reuse",0,2,0.)]:
                    key=(bank_id,start_id)
                    if key not in results:
                        bank=e.observations_for_action(bank_id)
                        if arm=="schedule_wide":bank=tuple(replace(o,error_radius=o.error_radius+study.SENSOR_INFLATION) for o in bank)
                        results[key]=evaluate_episode(e,query_index=bank_id,config=cfg,mode="joint_schedule_retry",
                              start_override=float(e.query_starts[start_id])+.02,observations_override=bank)
                    r=results[key];rw=study.row(e,r,arm,3101,"query_diagnostic")
                    rw.update(variant=name,query_cost=charge,total_cost_including_query=rw["loss"]+charge)
                    qrows.append(rw)
                fresh=results[(2,2)];hidden=results[(0,2)]
                qchecks.append({"parent":parent,"domain":domain,"controller":arm,
                    "same_start":True,"same_query_charge":True,"common_stream_retained":True,
                    "same_physical_path":all(np.array_equal(getattr(fresh["robot_trajectory"],k),getattr(hidden["robot_trajectory"],k))
                         for k in ("knots","positions","velocities","accelerations")),
                    "same_outcome":fresh["outcome"]==hidden["outcome"],
                    "fresh_completed":fresh["outcome"]=="completed","hidden_completed":hidden["outcome"]=="completed",
                    "fresh_failed":bool(fresh["failed"]),"hidden_failed":bool(hidden["failed"])})
    pd.DataFrame(qrows).to_csv(out/"query_rows.csv",index=False)
    study.write(out/"checks.json",{"targeted_geometry":checks,"matched_content":qchecks,
        "scope":protocol["targeted_scope"]+"; "+protocol["query_scope"]})
    study.write(out/"completion.json",{"complete":True,"targeted_parents":len(ids),"targeted_rows":len(rows),
        "query_parents":3*query_per_domain,"query_rows":len(qrows),
        "matched_content_comparisons":len(qchecks),"changed_paths":sum(not r["same_physical_path"] for r in qchecks),
        "changed_outcomes":sum(not r["same_outcome"] for r in qchecks),
        "files":{p.name:study.sha(p) for p in out.iterdir() if p.is_file()}})

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--query-per-domain",type=int,default=20)
    a=p.parse_args();run(a.out,a.query_per_domain)
