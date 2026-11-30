"""Independent frozen v10 follow-up; synthetic control and explicit scope.

The official image SLAM and measured CPU-time studies remain separate evidence
tracks. No outcome-dependent editing or selection on final tests is permitted.
"""
from __future__ import annotations
import os
for _thread_var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_thread_var, "1")
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
import gzip
import hashlib
import json
from pathlib import Path
import platform
import shutil
import time
import joblib
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode, ENVIRONMENT_CONFIG, FEATURE_NAMES
from workcell_r_v08.physics import PiecewiseTrajectory, continuous_clearance
from workcell_r_v08.audit_checks import independent_clearance
from workcell_r_v09.controller import ControllerConfig as OldConfig, evaluate_episode as old_evaluate
from workcell_r_v09.certification_v09 import certify_iut_family
from workcell_r_v08.certification import REQUIRED_ASSUMPTIONS
from .controller import ControllerConfig, evaluate_episode
from .selection import fit_selectors, freeze_selection, calibrate_selected_cost, calibrate_cost_envelope, coverage_report
from .certification import certify_constrained_family

ROOT = Path(__file__).resolve().parent
CATALOG = ((.04,8.),(.10,8.),(.04,4.),(.10,4.))
SENSOR_INFLATION = float(np.sqrt(3.)*(.025+.01))
CONFIG = {
 "version":"0.10-independent-followup",
 "runs":[2101,2203,2309],
 "seed_namespace":[20261126,1010],
 "counts":{"train":320,"selection":240,"calibration":320,"certification":2000,
           "test_per_domain":300,"stress":200},
 "controller_budget_s":.02,"selector_reservation_s":.02,
 "known_domains":["nominal","joint_shift"],
 "case_names":["stationary","drift","temporary_intrusion","recovery"],
 "selector_arms":["legacy_wait_retry","speed_adaptive","schedule_retry","schedule_catalog","schedule_wide"],
 "certificate_candidates":["schedule_retry","schedule_catalog","schedule_wide","learned_hgb","learned_gp"],
 "comparator":"legacy_wait_retry",
 "service_goal":{"completion_floor":.05,"completion_noninferiority_margin":.01,
                 "meaning":"preregistered research criterion based on prior development, not an industrial safety requirement"},
 "loss":{"completed":0.,"deferred":1.,"safe_abort":1.1,"failed":20.,
         "per_distinct_observation":.005,"per_guard_check":.001},
 "loss_support":[0.,21.],
 "loss_semantics":"legacy proxy retained for comparability; cached observation references are not acquisition charges",
 "support_caps":{"captures":104,"decisions":64},
 "family_delta_all_runs":.05,"risk_limit":.05,
 "clock":"fixed20ms compute reservations for main IID study; actual CPU overruns recorded, separate runtime study enforces watchdog",
 "sensor_inflation_wide":SENSOR_INFLATION,
 "extended_envelope":{"speed":4.,"acceleration":16.,"slab":.08,"actuator_catalog":CATALOG,
                      "scope":"uniform declaration for every domain, includes the fixed v09 stress generator support; no arbitrary OOD claim"},
 "calibration":"freeze lambda on selection; then independent selected-arm calibration, diagnostic only; no feedback into policy",
 "trace_retention":"all test failures, all test completion disagreements with baseline, and first3 parents per test domain/run retain full traces and trajectories",
 "bootstrap_replicates":2000,
 "scope":"synthetic point-clearance control; real RGB-D SLAM separate; no physical robot, phone, trained real PHT-LSTM or detector-ABC claim",
}
SPECS = {
 "legacy_wait_retry":("v09","joint_wait_retry",{}),
 "legacy_robust_wait_retry":("v09","joint_wait_retry",{"actuator_models":CATALOG}),
 "legacy_speed_fixed":("v09","speed_fixed",{}),
 "legacy_joint_fixed":("v09","joint_fixed",{}),
 "legacy_joint_adaptive":("v09","joint_adaptive",{}),
 "speed_adaptive":("v10","speed_adaptive",{}),
 "schedule_retry":("v10","joint_schedule_retry",{"max_capture_age_s":.2,"require_motion_consistency":True}),
 "schedule_catalog":("v10","joint_schedule_retry",{"max_capture_age_s":.2,"require_motion_consistency":True,"actuator_models":CATALOG}),
 "schedule_wide":("v10","joint_schedule_retry",{"max_capture_age_s":.2,"require_motion_consistency":True,"actuator_models":CATALOG,
                    "obstacle_speed_bound":4.,"obstacle_acceleration_bound":16.}),
}
SCALARS = ("outcome","started","failed","aborted","minimum_margin","first_violation","first_warning",
 "abort_at","applied_at","returned_home_at","task_end","actual_start","guard_checks","observations_used",
 "monitor_checks","trigger_reason","planned_speed","attempts","retries","home_wait_s","deadline",
 "compute_seconds_sum","reserved_compute_seconds","compute_watchdogs","measured_over_budget_events",
 "evaluation_end","post_horizon_constant_velocity_extension","actual_actuator_in_catalog",
 "first_abort_at","first_abort_applied_at","first_abort_reason","retry_search_entries","actual_reapproaches","last_search_reason")

def plain(v):
    if isinstance(v,dict): return {str(k):plain(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)): return [plain(x) for x in v]
    if isinstance(v,np.ndarray): return plain(v.tolist())
    if isinstance(v,(np.integer,np.bool_)): return v.item()
    if isinstance(v,(float,np.floating)): return float(v) if np.isfinite(v) else None
    if isinstance(v,Path): return str(v)
    return v

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(plain(value),indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    temporary.replace(path)

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()

def sources():
    files=list(ROOT.glob("*.py"))
    files += list((ROOT.parent/"workcell_r_v08").glob("*.py"))
    files += [ROOT.parent/"workcell_r_v09"/s for s in ("controller.py","state_bounds.py","selection.py","certification_v09.py")]
    return {str(p.relative_to(ROOT.parent)):sha(p) for p in sorted(set(files))}

def check_sources(protocol):
    for name,expected in protocol["sources"].items():
        if sha(ROOT.parent/name)!=expected: raise RuntimeError("Frozen source changed: "+name)

def parent_seed(run,stage,index,namespace=None):
    ns=CONFIG["seed_namespace"] if namespace is None else namespace
    a=np.random.SeedSequence([*ns,run,stage,index]).generate_state(2,dtype=np.uint32)
    return (int(a[0])<<31)^int(a[1])

def episodes(run,stage,n,domain,namespace):
    rng=np.random.default_rng(np.random.SeedSequence([*namespace,run,stage,999]))
    domains=np.where(rng.random(n)<.5,"nominal","joint_shift") if domain=="mixture" else [domain]*n
    # Stream deterministic inputs instead of retaining thousands of observation
    # banks and continuous paths concurrently. Identity/order are unchanged.
    class EpisodeStream:
        def __len__(self):return n
        def __iter__(self):
            for i,d in enumerate(domains):
                yield generate_episode(parent_seed(run,stage,i,namespace),str(d),with_labels=False)
    return EpisodeStream()

def make_config(domain,arm,record=False,enforce=False,cache=True):
    version,mode,changes=SPECS[arm]
    cls=OldConfig if version=="v09" else ControllerConfig
    cfg=cls(planning_budget_s=CONFIG["controller_budget_s"],enforce_compute_budget=enforce,record_state=record)
    cfg=replace(cfg,**changes)
    if version=="v10": cfg=replace(cfg,enable_cache=cache)
    # Domain chooses the simulated plant, never the policy's declared bounds.
    if domain=="out_of_bounds":cfg=replace(cfg,actual_control_delay_s=.10,actual_retreat_amax=4.)
    return cfg

def observations(e,arm):
    bank=e.observations_for_action(0)
    if arm=="schedule_wide":
        return tuple(replace(o,error_radius=o.error_radius+SENSOR_INFLATION) for o in bank)
    return bank

def evaluate(e,arm,*,record=False,enforce=False,cache=True,compute_times=None):
    cfg=make_config(e.domain,arm,record,enforce,cache)
    version,mode,_=SPECS[arm]
    f=old_evaluate if version=="v09" else evaluate_episode
    r=f(e,0,cfg,mode,start_override=float(e.query_starts[0])+CONFIG["selector_reservation_s"],
        observations_override=observations(e,arm),compute_times_override=compute_times)
    return r,cfg

def deferred(e):
    robot=PiecewiseTrajectory.stationary(0.,5.,[0,0,.9])
    score=continuous_clearance(robot,e.obstacle,0.,5.,.4)
    if score["failed"]: raise AssertionError("Protected home assumption broken")
    return {"outcome":"deferred","started":False,"failed":False,"aborted":False,
            "observations_used":0,"guard_checks":0,"monitor_checks":0,"attempts":0,"retries":0,
            "retry_search_entries":0,"actual_reapproaches":0,"compute_times_s":[],
            "compute_watchdogs":0,"measured_over_budget_events":0,"compute_seconds_sum":0.,
            "reserved_compute_seconds":0.,"home_wait_s":0.,"deadline":5.,"evaluation_end":5.,
            "trace":[],"robot_trajectory":robot,**score}

def row(e,r,name,run,stage):
    if r["observations_used"]>104 or r["guard_checks"]>64:raise AssertionError("Cost support cap")
    terminal=CONFIG["loss"][r["outcome"]]
    cost=terminal+.005*r["observations_used"]+.001*r["guard_checks"]
    if not 0<=cost<=21:raise AssertionError("Cost support")
    h=hashlib.sha256()
    for a in (e.obstacle.knots,e.obstacle.positions,e.obstacle.velocities,e.obstacle.accelerations):h.update(a.tobytes())
    d={k:r.get(k) for k in SCALARS}
    d.update(run=run,stage=stage,parent=e.seed,domain=e.domain,case=e.case,policy=name,
             completed=r["outcome"]=="completed",loss=cost,terminal_loss=terminal,
             observation_loss=.005*r["observations_used"],guard_loss=.001*r["guard_checks"],
             selected_configuration=name,obstacle_path_sha256=h.hexdigest(),
             selector_seconds=0.,selector_watchdog_triggered=False,
             compute_p95_s=float(np.quantile(r["compute_times_s"],.95)) if r["compute_times_s"] else 0.,
             compute_max_s=max(r["compute_times_s"],default=0.))
    if d["retry_search_entries"] is None:d["retry_search_entries"]=r.get("retries",0)
    if d["actual_reapproaches"] is None:d["actual_reapproaches"]=max(0,r.get("attempts",0)-1)
    return d

def audit(e,r,cfg,arm):
    robot=r["robot_trajectory"];end=r["evaluation_end"]
    from workcell_r_v09.controller import _extend_linear
    truth=_extend_linear(e.obstacle,end)
    score=independent_clearance(robot,truth,0.,end,cfg.radius)
    if abs(score["minimum_margin"]-r["minimum_margin"])>1e-8 or score["failed"]!=r["failed"]:
        raise AssertionError("Independent geometry mismatch")
    first,other=score["first_violation"],r["first_violation"]
    if (first is None)!=(other is None) or (first is not None and abs(first-other)>1e-7):
        raise AssertionError("Independent first-violation mismatch")
    bank=observations(e,arm);lookup={}
    for o in bank:lookup.setdefault(o.capture_id,[]).append(o)
    for t in r["trace"]:
        if abs(t["released_at"]-t["at"]-cfg.planning_budget_s)>1e-10:raise AssertionError("Reservation")
        for cid in t["used_capture_ids"]:
            if "utility-forecast" in cid:raise AssertionError("Hypothetical evidence")
            if cid not in lookup or not any(o.available_at<=t["at"]+1e-12 for o in lookup[cid]):
                raise AssertionError("Future/unavailable observation")
    if r["outcome"]=="completed":
        p,v,_=robot.state(r["task_end"])
        if r["task_end"]>cfg.task_deadline+1e-10 or np.linalg.norm(p-[0,0,cfg.home_z])>1e-8 or np.linalg.norm(v)>1e-8:
            raise AssertionError("Invalid physical completion")
    return {"passed":True,"geometry_error_m":abs(score["minimum_margin"]-r["minimum_margin"]),
            "checked_events":len(r["trace"]),"continuous_segments":score["continuous_segments"]}

def retain_record(e,r,cfg,arm,reason):
    tr=r["robot_trajectory"]
    return {"parent":e.seed,"domain":e.domain,"case":e.case,"policy":arm,"retention_reason":reason,
        "config":asdict(cfg),"trace":r["trace"],"attempt_records":r.get("attempt_records",[]),
        "state_cache_counts":r.get("state_cache_counts",{}),
        "robot_knots":tr.knots,"robot_positions":tr.positions,"robot_velocities":tr.velocities,
        "robot_accelerations":tr.accelerations,"minimum_margin":r["minimum_margin"],
        "first_violation":r["first_violation"],"compute_times_s":r["compute_times_s"]}

def stage(folder,run,name,items,arms,model=None,is_test=False):
    receipt_path=folder/(name+"_receipt.json")
    if receipt_path.exists():
        receipt=json.loads(receipt_path.read_text())
        if receipt["run"]!=run or receipt["stage"]!=name or receipt["arms"]!=arms or receipt["parents"]!=len(items):
            raise RuntimeError("Checkpoint identity mismatch")
        for file,expected in receipt["files"].items():
            if sha(folder/file)!=expected:raise RuntimeError("Checkpoint changed: "+file)
        frame=pd.read_csv(folder/(name+".csv"))
        with np.load(folder/(name+".npz")) as saved:data={k:saved[k].copy() for k in saved.files}
        print(json.dumps({"run":run,"stage":name,"reused_verified_checkpoint":True}),flush=True)
        return frame,data
    unfinished=[folder/(name+suffix) for suffix in (".csv",".npz","_traces.jsonl.gz","_audit.json")]
    unfinished=[p for p in unfinished if p.exists()]
    if unfinished:
        archive=folder/"incomplete_stages"/(name+"_"+str(time.time_ns()));archive.mkdir(parents=True)
        for p in unfinished:shutil.move(str(p),str(archive/p.name))
    rows=[];ids=[];features=[];costs=[];completed=[];timing=[];audits=[]
    trace_path=folder/(name+"_traces.jsonl.gz")
    with gzip.open(trace_path,"wt") as trace_file:
        for i,e in enumerate(items):
            rr={};results={};configs={}
            for arm in arms:
                r,cfg=evaluate(e,arm,record=is_test and i<3)
                results[arm]=r;configs[arm]=cfg
                rr[arm]=row(e,r,arm,run,name);rows.append(rr[arm])
                for t in r["trace"]:
                    timing.append((e.seed,arms.index(arm),t["at"],t["compute_s"],t["stage"]))
                if is_test:
                    audits.append({"parent":e.seed,"policy":arm,**audit(e,r,cfg,arm)})
            dr=row(e,deferred(e),"always_defer",run,name);dr["selected_configuration"]="defer";rows.append(dr)
            if model is not None:
                for method in ("hgb","gp"):
                    tic=time.perf_counter();pred=model.predict(e.pre_features,method=method);elapsed=time.perf_counter()-tic
                    choice=int(pred[method+"_action"][0])
                    selected="defer" if choice==len(model.arms) else model.arms[choice]
                    rows.append({**(dr if selected=="defer" else rr[selected]),"policy":"learned_"+method,
                                 "selected_configuration":selected,"selector_seconds":elapsed})
            base=results.get("legacy_wait_retry")
            if is_test:
                for arm,r in results.items():
                    reasons=[]
                    if i<3:reasons.append("first3")
                    if r["failed"]:reasons.append("failure")
                    if base is not None and (r["outcome"]=="completed")!=(base["outcome"]=="completed"):reasons.append("completion_disagreement")
                    if reasons:
                        trace_file.write(json.dumps(plain(retain_record(e,r,configs[arm],arm,reasons)),separators=(",",":"),allow_nan=False)+"\n")
            ids.append(e.seed);features.append(e.pre_features)
            costs.append([rr[a]["loss"] for a in CONFIG["selector_arms"]])
            completed.append([rr[a]["completed"] for a in CONFIG["selector_arms"]])
    frame=pd.DataFrame(rows)
    frame.to_csv(folder/(name+".csv"),index=False)
    ta=np.asarray(timing,dtype=object)
    data={"parent":np.asarray(ids,dtype=np.int64),"pre":np.asarray(features,float),
          "cost":np.asarray(costs,float),"completed":np.asarray(completed,bool),
          "timing_parent":np.asarray(ta[:,0],np.int64),"timing_arm":np.asarray(ta[:,1],np.uint8),
          "timing_at":np.asarray(ta[:,2],float),"timing_seconds":np.asarray(ta[:,3],float),
          "timing_stage":np.asarray(ta[:,4],str),"timing_arm_names":np.asarray(arms,str)}
    np.savez_compressed(folder/(name+".npz"),**data)
    if audits:write(folder/(name+"_audit.json"),{"passed":all(a["passed"] for a in audits),"audits":audits})
    files=[folder/(name+suffix) for suffix in (".csv",".npz","_traces.jsonl.gz","_audit.json")]
    write(receipt_path,{"run":run,"stage":name,"arms":arms,"parents":len(items),
                        "files":{p.name:sha(p) for p in files if p.exists()}})
    print(json.dumps({"run":run,"stage":name,"parents":len(items),"rows":len(frame)}),flush=True)
    return frame,data

def certificate(frame,delta):
    names=CONFIG["certificate_candidates"]
    parents=frame.drop_duplicates("parent").set_index("parent").sort_index()
    def matrix(field,columns):
        return frame.pivot(index="parent",columns="policy",values=field).reindex(index=parents.index,columns=columns).to_numpy()
    groups={"all":np.ones(len(parents),bool)}
    for d in CONFIG["known_domains"]:groups[d]=(parents.domain==d).to_numpy()
    for k,c in enumerate(CONFIG["case_names"]):
        groups[c]=(parents["case"]==k).to_numpy()
        for d in CONFIG["known_domains"]:groups[d+"__"+c]=((parents["case"]==k)&(parents.domain==d)).to_numpy()
    args=dict(executed=matrix("started",names),failed=matrix("failed",names),groups=groups,
              policy_names=names,independent_unit_ids=list(parents.index),
              alpha=.05,delta=delta,min_executions=1,assumptions={k:True for k in REQUIRED_ASSUMPTIONS},
              completed=matrix("completed",names),comparator_completed=matrix("completed",[CONFIG["comparator"]])[:,0],
              losses=matrix("loss",names),comparator_losses=matrix("loss",[CONFIG["comparator"]])[:,0],
              loss_bounds=(0.,21.),maximum_mean_loss=1.,comparator_name=CONFIG["comparator"])
    constrained=certify_constrained_family(**args,completion_margin=.01,minimum_completion=.05)
    legacy=certify_iut_family(**args)
    return {"constrained":constrained,"legacy_superiority_reference":legacy,
            "scope":"two labeled gates, only constrained gate is registered for v10; declared synthetic population and fixed clock only",
            "future_population_match":"assumed condition, not empirically verified"}

def freeze(out,smoke=False):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    cfg=json.loads(json.dumps(plain(CONFIG)))
    if smoke:
        cfg["runs"]=[9902101];cfg["seed_namespace"]=[20261126,1009]
        cfg["counts"]={"train":40,"selection":24,"calibration":24,"certification":32,"test_per_domain":8,"stress":8}
    protocol={"config":cfg,"arm_specs":plain(SPECS),"environment":ENVIRONMENT_CONFIG,
              "features":FEATURE_NAMES,"sources":sources(),"registered_unix":time.time(),
              "smoke":smoke,"python":platform.python_version(),
              "baseline_preservation_sha256":sha(ROOT/"baseline_preservation.json")}
    p=out/"protocol.json"
    if p.exists():
        old=json.loads(p.read_text())
        for key in ("config","arm_specs","environment","features","sources","smoke"):
            if old[key]!=protocol[key]:raise RuntimeError("Frozen protocol changed; use new explicitly labeled output")
        return old
    write(p,protocol);return protocol

def run_one(out,run):
    out=Path(out);protocol=json.loads((out/"protocol.json").read_text());check_sources(protocol)
    counts=protocol["config"]["counts"];namespace=protocol["config"]["seed_namespace"]
    folder=out/f"run_{run}";folder.mkdir(exist_ok=True)
    completed=folder/"complete.json"
    if completed.exists():
        saved=json.loads(completed.read_text())
        if saved["protocol_sha256"]!=sha(out/"protocol.json"):raise RuntimeError("Completed run protocol mismatch")
        for file,expected in saved["files"].items():
            if sha(folder/file)!=expected:raise RuntimeError("Completed run changed: "+file)
        return saved
    run_start=folder/"run_started.json"
    if run_start.exists():
        checkpoint=json.loads(run_start.read_text())
        if checkpoint["protocol_sha256"]!=sha(out/"protocol.json"):raise RuntimeError("Partial run protocol mismatch")
    else:
        if any(folder.iterdir()):raise RuntimeError("Unidentified partial run must be preserved")
        checkpoint={"run":run,"protocol_sha256":sha(out/"protocol.json"),"started_unix":time.time()}
        write(run_start,checkpoint)
    started=checkpoint["started_unix"]
    def perform(name,stage_id,n,domain,arms,model=None,test=False):
        check_sources(protocol)
        return stage(folder,run,name,episodes(run,stage_id,n,domain,namespace),arms,model,test)
    core=CONFIG["selector_arms"]
    tr,td=perform("train",11,counts["train"],"mixture",core)
    model=fit_selectors(td["pre"],td["cost"],td["completed"],core,run,parent_ids=td["parent"])
    se,sd=perform("selection",12,counts["selection"],"mixture",core)
    ref=se[se.policy==CONFIG["comparator"]].set_index("parent").reindex(sd["parent"]).completed.to_numpy(bool)
    chosen=freeze_selection(model,sd["pre"],sd["cost"],sd["completed"],ref,parent_ids=sd["parent"],
                            completion_floor=.05,noninferiority_margin=.01)
    write(folder/"selection_freeze.json",chosen)
    ca,cd=perform("calibration",13,counts["calibration"],"mixture",core,model)
    cal={}
    for method in ("hgb","gp"):
        cal[method]=calibrate_selected_cost(model,cd["pre"],cd["cost"],method,coverage=.9,parent_ids=cd["parent"])
    write(folder/"selected_cost_calibration.json",cal)
    joint=calibrate_cost_envelope(model,cd["pre"],cd["cost"],coverage=.9,parent_ids=cd["parent"])
    write(folder/"joint_cost_calibration.json",joint)
    # A resumed fit must represent the exact same prediction functions before
    # a previously written model/checkpoint can be reused.
    if (folder/"model_freeze.json").exists():
        old_freeze=json.loads((folder/"model_freeze.json").read_text())
        if sha(folder/"selectors.joblib")!=old_freeze["model_sha256"]:raise RuntimeError("Saved model changed")
        old_model=joblib.load(folder/"selectors.joblib")
        if any(model.policy_fingerprint(m)!=old_model.policy_fingerprint(m) for m in ("hgb","gp")):
            raise RuntimeError("Resumed fit changed the frozen policy")
        model=old_model
    else:joblib.dump(model,folder/"selectors.joblib")
    write(folder/"model_freeze.json",{"model_sha256":sha(folder/"selectors.joblib"),"selection_sha256":sha(folder/"selection_freeze.json"),"calibration_sha256":sha(folder/"selected_cost_calibration.json")})
    ce,ced=perform("certification",14,counts["certification"],"mixture",core,model)
    cert=certificate(ce,CONFIG["family_delta_all_runs"]/len(protocol["config"]["runs"]))
    write(folder/"certificate.json",cert)
    tests=[]
    for name,num,domain,stage_id in [
        ("test_nominal",counts["test_per_domain"],"nominal",15),
        ("test_joint_shift",counts["test_per_domain"],"joint_shift",16),
        ("test_out_of_bounds",counts["stress"],"out_of_bounds",17)]:
        f,d=perform(name,stage_id,num,domain,list(SPECS),model,True);tests.append(f)
        cov={}
        for method in ("hgb","gp"):
            active=f[f.policy=="learned_"+method].set_index("parent").reindex(d["parent"]).started.to_numpy(bool)
            cov[method]=coverage_report(model,d["pre"],d["cost"],method,started=active)
        write(folder/(name+"_coverage.json"),cov)
    pd.concat(tests,ignore_index=True).to_csv(folder/"test_outcomes.csv",index=False)
    done={"complete":True,"run":run,"elapsed_seconds":time.time()-started,
          "protocol_sha256":sha(out/"protocol.json"),
          "files":{p.name:sha(p) for p in folder.iterdir() if p.is_file()},
          "passed_policy_names":cert["constrained"].get("certified_policy_names",[])}
    write(folder/"complete.json",done)
    print(json.dumps({"run":run,"completed":True,"elapsed_s":done["elapsed_seconds"],"passed":done["passed_policy_names"]}),flush=True)
    return done

def summarize(out):
    out=Path(out);protocol=json.loads((out/"protocol.json").read_text());check_sources(protocol)
    frames=[pd.read_csv(out/f"run_{r}"/"test_outcomes.csv") for r in protocol["config"]["runs"]]
    df=pd.concat(frames,ignore_index=True);df.to_csv(out/"test_outcomes.csv",index=False)
    summaries=[]
    for domain in ["nominal","joint_shift","out_of_bounds","known"]:
        g=df[df.domain.isin(["nominal","joint_shift"])] if domain=="known" else df[df.domain==domain]
        for policy,x in g.groupby("policy"):
            summaries.append({"domain":domain,"policy":policy,"requests":len(x),"started":int(x.started.sum()),
                "completed":int(x.completed.sum()),"failed":int(x.failed.sum()),"completion_rate":x.completed.mean(),
                "failure_started":x.failed.sum()/x.started.sum() if x.started.sum() else None,
                "loss":x.loss.mean(),"terminal_loss":x.terminal_loss.mean(),"observation_loss":x.observation_loss.mean(),
                "guard_loss":x.guard_loss.mean(),"mean_observations":x.observations_used.mean(),
                "mean_checks":x.guard_checks.mean(),"actual_reapproaches":int(x.actual_reapproaches.sum())})
    pd.DataFrame(summaries).to_csv(out/"pooled_metrics.csv",index=False)
    write(out/"completion.json",{"complete":True,"runs":protocol["config"]["runs"],
          "test_parents":int(df.parent.nunique()),"test_policy_rows":len(df),"scope":CONFIG["scope"]})
    return summaries

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--smoke",action="store_true")
    p.add_argument("--workers",type=int,default=3);p.add_argument("--freeze-only",action="store_true")
    a=p.parse_args();protocol=freeze(a.out,a.smoke)
    if a.freeze_only:return
    if a.workers==1:
        for r in protocol["config"]["runs"]:run_one(a.out,r)
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            futures=[pool.submit(run_one,a.out,r) for r in protocol["config"]["runs"]]
            for f in as_completed(futures):f.result()
    summarize(a.out)

if __name__=="__main__":main()
