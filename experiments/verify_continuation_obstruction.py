"""Independent admissibility and outcome checks for serialized physical witnesses."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory,retreat_robot,continuous_clearance
from workcell_r_v12.global_viability import CFG,ENVELOPE,HOME
from workcell_r_v12.priority_control import Transport,coupled,context
from workcell_r_v12.supervisor import evaluate_with_guard
from workcell_r_v12.contracts import PermitLease


def require(value,message):
    if not value:
        raise ValueError(message)


def trajectory(value):
    result=PiecewiseTrajectory(**{k:np.asarray(v,dtype=float) for k,v in value.items()})
    dt=np.diff(result.knots)[:,None]
    pos=np.diff(result.positions,axis=0)-result.velocities[:-1]*dt-0.5*result.accelerations*dt*dt
    vel=np.diff(result.velocities,axis=0)-result.accelerations*dt
    require(np.max(np.abs(pos))<1e-7 and np.max(np.abs(vel))<1e-7,"Piecewise dynamics")
    return result


def max_abs_z(plan):
    values=list(plan.positions[:,2])
    for i,dt in enumerate(np.diff(plan.knots)):
        a=float(plan.accelerations[i,2])
        if abs(a)>1e-12:
            u=-float(plan.velocities[i,2])/a
            if 0<u<dt:
                values.append(plan.positions[i,2]+plan.velocities[i,2]*u+0.5*a*u*u)
    return float(np.max(np.abs(values)))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("study",type=Path)
    parser.add_argument("diagnostic",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    started_unix=time.time()
    data=json.loads(args.diagnostic.read_text())
    require(not args.out.exists(),"Audit output exists")
    expected_samples=set()
    expected_parents=set()
    for file in sorted((args.study/"pilot").glob("*.json.gz")):
        with gzip.open(file,"rt",encoding="utf8") as f:
            saved=json.load(f)
        if saved["domain"]=="out_of_bounds":
            continue
        expected_parents.add(saved["parent"])
        original_record=next(r for r in saved["rows"] if r["arm"]=="brake_resume")
        choices=[r for r in original_record["trace"]
                 if r["action"]=="brake_hold" and r["planning_calls"]>1]
        count=min(3,len(choices))
        indices=([0] if count==1 else
                 [j*(len(choices)-1)//(count-1) for j in range(count)] if count else [])
        expected_samples.update((saved["parent"],choices[i]["t"]) for i in indices)
    require(not data["exclusions"],"This audit requires all selected launches to be constructed")
    actual_samples=[(r["parent"],r["inspection"]) for r in data["rows"]]
    require(len(actual_samples)==len(set(actual_samples)) and
            set(actual_samples)==expected_samples,"Incomplete or changed first/middle/last selection")
    require({r["parent"] for r in data["parents"]}==expected_parents and
            len(expected_parents)==data["known_parents"],"Known parent denominator")
    episodes={}
    original={}
    verified=counterexamples=violating_models=guards_allowed=0
    max_prefix=0.0
    model_outcomes=[]
    for row in data["rows"]:
        key=row["parent"]
        if key not in episodes:
            episodes[key]=generate_episode(int(key),row["domain"],with_labels=False)
            with gzip.open(args.study/"pilot"/(key+".json.gz"),"rt",encoding="utf8") as f:
                record=json.load(f)
            original[key]=next(r for r in record["rows"] if r["arm"]=="brake_resume")
        episode=episodes[key]
        record=original[key]
        observed_row=next(t for t in record["trace"] if abs(t["t"]-row["inspection"])<1e-10)
        require(observed_row["action"]=="brake_hold" and observed_row["planning_calls"]>1,"Sampling provenance")
        require(abs(observed_row["deadline"]-row["fallback_issue"])<1e-10,"Fallback schedule")
        witness=trajectory(row["witness_path"])
        task=trajectory(row["task_path"])
        now=row["inspection"]
        prior=trajectory(record["paths"][observed_row["path"]])
        release=row["release"]
        require(abs(release-observed_row["release"])<1e-10,"Task release provenance")
        prefix_knots=np.unique(np.r_[0.,release,task.knots[task.knots<release],
                                    prior.knots[prior.knots<release]])
        prefix_samples=np.unique(np.r_[prefix_knots,(prefix_knots[:-1]+prefix_knots[1:])/2])
        p0,v0,_=prior.state(prefix_samples)
        p1,v1,_=task.state(prefix_samples)
        require(max(np.max(np.abs(p0-p1)),np.max(np.abs(v0-v1)))<1e-8,
                "Rejected task changed its executable prefix")
        require(np.max(np.linalg.norm(task.velocities,axis=1))<=1.6+1e-8 and
                np.max(np.linalg.norm(task.accelerations,axis=1))<=8+1e-8,
                "Nominal task motion bounds")
        longest=current=0.0
        for i,dt in enumerate(np.diff(task.knots)):
            current=(current+float(dt) if max(abs(task.positions[i,2]),
                     abs(task.velocities[i,2]),abs(task.accelerations[i,2]))<1e-8 else 0.0)
            longest=max(longest,current)
        require(longest>=record["dwell"]-1e-8,"Full continuous dwell")
        finish=row["full_task_finish"]
        require(finish<=5+1e-8 and np.linalg.norm(task.position(finish)-[0,0,HOME])<1e-8
                and np.linalg.norm(task.state(finish)[1])<1e-8,"Task deadline and rest at home")
        require(np.max(np.linalg.norm(witness.velocities,axis=1))<=4+1e-8,"Obstacle speed")
        require(np.max(np.linalg.norm(witness.accelerations,axis=1))<=16+1e-8,"Obstacle acceleration")
        require(max_abs_z(witness)<=0.08+1e-8,"Obstacle slab")
        knots=np.unique(np.r_[episode.obstacle.knots[episode.obstacle.knots<now],
                              witness.knots[witness.knots<now],now])
        samples=np.unique(np.r_[knots,(knots[:-1]+knots[1:])/2])
        p0,v0,_=episode.obstacle.state(samples)
        p1,v1,_=witness.state(samples)
        error=float(max(np.max(np.abs(p0-p1)),np.max(np.abs(v0-v1))))
        max_prefix=max(max_prefix,error)
        require(error<1e-8,"Exact physical past was changed")
        obs=[o for o in episode.observations_for_action(0) if o.available_at<=now]
        require(len(obs)==row["observed_packets"],"Observation count")
        for o in obs:
            require(o.captured_at<=now and
                    np.linalg.norm(o.position-witness.position(o.captured_at))<=
                    o.error_radius+ENVELOPE.sensor_support_inflation+1e-8,
                    "Witness contradicts available observation")
        transport=Transport(episode.observations_for_action(0))
        state=transport.at(now,coupled)
        lease,guard=evaluate_with_guard(context(state),task,now,CFG,ENVELOPE)
        allowed=isinstance(lease,PermitLease)
        guards_allowed+=allowed
        require(not allowed,"Sampled fast task was not rejected by the causal supervisor")
        outcomes=[]
        per_model=[]
        for delay,amax in ENVELOPE.actuator_models:
            applied=min(5,row["fallback_issue"]+delay)
            backup,home=retreat_robot(task,applied,horizon=5,home_z=HOME,amax=amax,vmax=1.6)
            physical=continuous_clearance(backup,witness,now,max(home,now+1e-8),radius=0.4)
            recorded=next(m for m in row["models"] if m["delay"]==delay and m["amax"]==amax)
            require(physical["failed"]==recorded["failed"] and
                    abs(physical["minimum_margin"]-recorded["minimum_margin"])<1e-8,"Collision recount")
            outcomes.append(bool(physical["failed"]))
            per_model.append(dict(delay=delay,amax=amax,applied_at=applied,home_at=home,**physical))
        violating_models+=sum(outcomes)
        counterexamples+=any(outcomes)
        verified+=1
        model_outcomes.append(dict(parent=key,inspection=now,guard_reason=guard["reason"],
                                   guard_margin=guard["lower_margin"],physical_counterexample=any(outcomes),
                                   models=per_model))
    require(verified==data["sampled_launches"] and counterexamples==data["physical_counterexample_launches"],
            "Aggregate recount")
    result=dict(status="PASS",diagnostic_sha256=hashlib.sha256(args.diagnostic.read_bytes()).hexdigest(),
                verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                started_unix=started_unix,finished_unix=time.time(),
                serialized_witnesses_verified=verified,
                deterministic_sampling_verified=True,
                task_prefix_dwell_home_checks=verified,
                physical_counterexamples=counterexamples,
                violating_actuator_paths=violating_models,
                allowed_sampled_tasks=guards_allowed,
                maximum_exact_past_error=max_prefix,
                assumptions=dict(speed=4.0,acceleration=16.0,slab=0.08,
                                 full_sensor_support=True,actuator_models=ENVELOPE.actuator_models),
                scope="sampled rejected task plans only; no policy-general or hardware certification",
                rows=model_outcomes)
    with args.out.open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write("\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)


if __name__=="__main__":
    main()
