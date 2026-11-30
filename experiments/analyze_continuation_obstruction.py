"""Post-hoc physical counterexamples for denied fast-task launches.

Ground truth is used only here, after the locked controller study has ended.
An adversary preserves the exact physical past and then moves within 4/16.
This is diagnostic evidence for sampled plans, not an online controller or a
proof that every possible policy or scene is infeasible.
"""
from __future__ import annotations
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
import platform
import time
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory, _Builder, _upward_to_home, retreat_robot, continuous_clearance
from workcell_r_v12.controller import _splice
from workcell_r_v12.global_viability import CFG,ENVELOPE,HOME
from workcell_r_v12.continuation_control import complete_plan

MAX_LAUNCHES_PER_PARENT=3


def read_record(value):
    return PiecewiseTrajectory(**{k:np.asarray(v,dtype=float) for k,v in value.items()})


def adversarial_continuation(truth, now):
    p,v,_=truth.state(now)
    radius=float(np.linalg.norm(p[:2]))
    if radius<1e-8:
        raise ValueError("Origin direction undefined")
    unit=p[:2]/radius
    radial_speed=float(v[:2]@unit)
    if np.linalg.norm(v[:2]-radial_speed*unit)>1e-8 or abs(v[2])>1e-8:
        raise ValueError("Nonradial past is outside this diagnostic family")
    b=_Builder(now,[0,0,-radius],[0,0,-radial_speed])
    _upward_to_home(b,0.0,ENVELOPE.obstacle_acceleration,ENVELOPE.obstacle_speed)
    arrived=b.k[-1]
    if arrived>CFG.horizon:
        raise ValueError("Adversary cannot reach rest at the origin by the horizon")
    b.append(CFG.horizon-arrived,[0,0,0])
    z=b.trajectory()
    positions=np.column_stack((-z.positions[:,2,None]*unit,np.full(len(z.knots),p[2])))
    velocities=np.column_stack((-z.velocities[:,2,None]*unit,np.zeros(len(z.knots))))
    accelerations=np.column_stack((-z.accelerations[:,2,None]*unit,np.zeros(len(z.knots)-1)))
    tail=PiecewiseTrajectory(z.knots,positions,velocities,accelerations)
    result=_splice(truth,tail,now)
    times=np.unique(np.r_[truth.knots[truth.knots<=now],now])
    prefix_error=float(np.max(np.abs(result.position(times)-truth.position(times))))
    prefix_velocity_error=float(np.max(np.abs(result.state(times)[1]-truth.state(times)[1])))
    speed=float(np.max(np.linalg.norm(result.velocities,axis=1)))
    acceleration=float(np.max(np.linalg.norm(result.accelerations,axis=1)))
    slab=float(np.max(np.abs(result.positions[:,2])))
    if max(prefix_error,prefix_velocity_error)>1e-8 or speed>4+1e-8 or acceleration>16+1e-8 or slab>0.08+1e-8:
        raise AssertionError("Invalid adversarial physical continuation")
    return result,dict(prefix_position_error=prefix_error,prefix_velocity_error=prefix_velocity_error,
                       maximum_speed=speed,maximum_acceleration=acceleration,
                       maximum_absolute_z=slab,origin_rest_at=arrived)


def actual_minimum_z(record):
    if record.get("backup_path"):
        p=read_record(record["backup_path"]["path"])
    else:
        last=[t for t in record["trace"] if t["permitted"]][-1]
        p=read_record(record["paths"][last["path"]])
    minimum=float(p.positions[:,2].min())
    for i,dt in enumerate(np.diff(p.knots)):
        a=float(p.accelerations[i,2])
        if abs(a)>1e-12:
            t=-float(p.velocities[i,2])/a
            if 0<t<dt:
                minimum=min(minimum,float(p.positions[i,2]+p.velocities[i,2]*t+0.5*a*t*t))
    return minimum


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("study",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    started_unix=time.time()
    if args.out.exists():
        raise ValueError("Diagnostic output already exists")
    receipt=json.loads((args.study/"receipt.json").read_text())
    if not receipt["source_locked"] or receipt["independent"]["status"]!="PASS":
        raise ValueError("Diagnostic requires a completed locked study")
    rows=[]
    parents=[]
    excluded=Counter()
    for file in sorted((args.study/"pilot").glob("*.json.gz")):
        with gzip.open(file,"rt",encoding="utf8") as f:
            data=json.load(f)
        if data["domain"]=="out_of_bounds":
            continue
        record=next(r for r in data["rows"] if r["arm"]=="brake_resume")
        episode=generate_episode(int(data["parent"]),data["domain"],with_labels=False)
        choices=[t for t in record["trace"] if t["action"]=="brake_hold" and t["planning_calls"]>1]
        indices=np.unique(np.linspace(0,len(choices)-1,min(MAX_LAUNCHES_PER_PARENT,len(choices))).astype(int)) if choices else []
        parent_rows=[]
        for index in indices:
            t=choices[int(index)]
            prefix=read_record(record["paths"][t["path"]])
            try:
                task,details=complete_plan(prefix,t["release"],record["dwell"],(1.6,1.6))
                adversary,proof=adversarial_continuation(episode.obstacle,t["t"])
            except ValueError as e:
                excluded[str(e)]+=1
                continue
            observed=[o for o in episode.observations_for_action(0)
                      if o.available_at<=t["t"] and o.captured_at<=t["t"]]
            misses=int(sum(np.linalg.norm(o.position-adversary.position(o.captured_at))>
                           o.error_radius+ENVELOPE.sensor_support_inflation+1e-8 for o in observed))
            if misses:
                raise AssertionError("Witness contradicts available sensor support")
            results=[]
            for delay,amax in ENVELOPE.actuator_models:
                applied=min(CFG.horizon,t["deadline"]+delay)
                backup,home=retreat_robot(task,applied,horizon=5,home_z=HOME,amax=amax,vmax=1.6)
                result=continuous_clearance(backup,adversary,t["t"],max(home,t["t"]+1e-8),radius=0.4)
                results.append(dict(delay=delay,amax=amax,minimum_margin=result["minimum_margin"],
                                    failed=result["failed"],first_violation=result["first_violation"]))
            row=dict(parent=data["parent"],domain=data["domain"],inspection=t["t"],
                     release=t["release"],fallback_issue=t["deadline"],profile=[1.6,1.6],full_task_finish=details["finish"],
                     witness_path={k:v.tolist() for k,v in vars(adversary).items()},
                     task_path={k:v.tolist() for k,v in vars(task).items()},
                     observed_packets=len(observed),sensor_support_misses=misses,
                     witness_proof=proof,models=results,
                     unsafe_for_some_catalog_model=any(x["failed"] for x in results))
            rows.append(row)
            parent_rows.append(row)
        parents.append(dict(parent=data["parent"],domain=data["domain"],
                            actual_minimum_z=actual_minimum_z(record),
                            sampled_launches=len(parent_rows),
                            counterexample_launches=sum(r["unsafe_for_some_catalog_model"] for r in parent_rows),
                            brake_hold_permissions=record["brake_hold_permissions"]))
    outcome=dict(version="posthoc-radial-continuation-1",
                 started_unix=started_unix,finished_unix=time.time(),
                 host=platform.platform(),python=sys.version,
                 resource_profile=dict(workers=1,omp_threads=os.environ.get("OMP_NUM_THREADS"),
                     openblas_threads=os.environ.get("OPENBLAS_NUM_THREADS"),
                     mkl_threads=os.environ.get("MKL_NUM_THREADS"),
                     concurrent_authorized_work="native SLAM study; no isolated timing claim"),
                 protocol_sha256=hashlib.sha256((ROOT/"experiments/CONTINUATION_OBSTRUCTION_PROTOCOL.md").read_bytes()).hexdigest(),
                 study_registration=receipt["registration_head"],
                 diagnostic_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 scope="post-hoc physical witnesses for sampled rejected fast task plans; no policy-general impossibility proof",
                 sampling="first middle last braking-hold launch per known pilot parent, at most three",
                 known_parents=len(parents),sampled_launches=len(rows),
                 physical_counterexample_launches=sum(r["unsafe_for_some_catalog_model"] for r in rows),
                 parents_with_counterexample=sum(p["counterexample_launches"]>0 for p in parents),
                 actuator_paths=len(rows)*4,
                 violating_actuator_paths=sum(m["failed"] for r in rows for m in r["models"]),
                 prefix_position_error_max=max((r["witness_proof"]["prefix_position_error"] for r in rows),default=0.0),
                 prefix_velocity_error_max=max((r["witness_proof"]["prefix_velocity_error"] for r in rows),default=0.0),
                 sensor_support_misses=sum(r["sensor_support_misses"] for r in rows),
                 exclusions=dict(excluded),parents=parents,rows=rows)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open("x",encoding="utf8") as f:
        json.dump(outcome,f,indent=2,allow_nan=False)
        f.write("\n")
    print(json.dumps({k:v for k,v in outcome.items() if k not in ("parents","rows")}),flush=True)


if __name__=="__main__":
    main()
