"""Readback audit of parent identity, physical continuity and permit coverage."""
from __future__ import annotations
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import numpy as np
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v12.global_viability import CFG,ENVELOPE,HOME


def require(condition, message):
    if not condition:
        raise ValueError(message)


def path(value):
    return PiecewiseTrajectory(**{k:np.asarray(v,dtype=float) for k,v in value.items()})


def dwell(plan):
    longest=current=0.0
    for i,dt in enumerate(np.diff(plan.knots)):
        current=(current+float(dt) if
            max(abs(plan.positions[i,2]),abs(plan.velocities[i,2]),abs(plan.accelerations[i,2]))<1e-8 else 0.0)
        longest=max(longest,current)
    return longest


def validate(out,phases=("smoke","pilot")):
    seen=set()
    trajectories=inspections=permits=prefixes=fallbacks=0
    longest_drift=0.0
    for phase in phases:
        folder=out/phase
        parents=json.loads((folder/"parents.json").read_text())
        expected={p["parent"]:p["domain"] for p in parents}
        files=list(folder.glob("*.json.gz"))
        require(len(files)==len(expected),"Incomplete parent files")
        require(not seen.intersection(expected),"Parent reused across phases")
        seen.update(expected)
        rows=[]
        for file in files:
            with gzip.open(file,"rt",encoding="utf8") as f:
                parent=json.load(f)
            require(parent["parent"] in expected and parent["domain"]==expected[parent["parent"]],"Parent metadata")
            require(file.name==parent["parent"]+".json.gz","Parent filename")
            require({r["arm"] for r in parent["rows"]}=={"rolling_joint","brake_resume"},"Missing paired arms")
            for record in parent["rows"]:
                trajectories+=1
                last=None
                prior=PiecewiseTrajectory.stationary(0,5,[0,0,HOME])
                for row in record["trace"]:
                    inspections+=1
                    require(row["available"] is None or row["available"]<=row["t"]+1e-10,"Future observation")
                    require(row["latest_release_available"] is None or
                            row["latest_release_available"]<=row["t"]+0.02+1e-10,"Future release observation")
                    if not row["permitted"]:
                        continue
                    permits+=1
                    require(row["models"]==4 and row["fresh_valid"] and not row["new_epoch"],"Invalid permit provenance")
                    require(abs(row["release"]-row["t"]-0.02)<1e-8,"Release timing")
                    require(abs(row["deadline"]-row["t"]-0.14)<1e-8,"Full lease deadline")
                    if last is not None:
                        drift=abs(last["deadline"]-row["release"])
                        longest_drift=max(longest_drift,drift)
                        require(drift<1e-8,"Lease gap")
                    if record["arm"]=="brake_resume":
                        candidate=path(record["paths"][row["path"]])
                        sample=np.unique(np.r_[0.,row["release"],
                            prior.knots[prior.knots<row["release"]],
                            candidate.knots[candidate.knots<row["release"]]])
                        p0,v0,_=prior.state(sample)
                        p1,v1,_=candidate.state(sample)
                        require(np.max(np.abs(p0-p1))<1e-7 and np.max(np.abs(v0-v1))<1e-7,"Executable prefix changed")
                        require(np.max(np.abs(candidate.accelerations[:,2]))<=8+1e-8,"Nominal acceleration")
                        require(np.max(np.abs(candidate.velocities[:,2]))<=1.6+1e-8,"Nominal speed")
                        require({(m["delay"],m["amax"]) for m in row["guard_models"]}==set(ENVELOPE.actuator_models),"Catalog members")
                        require(all(m["home_at"]<=5+1e-8 and m["lower_margin"]>=0.005-1e-8 for m in row["guard_models"]),"Backup completeness or guard margin")
                        prior=candidate
                        prefixes+=1
                    last=row
                if record["fallback_command"] is not None:
                    require(last is not None,"Fallback without preceding lease")
                    drift=abs(record["fallback_command"]-last["deadline"])
                    longest_drift=max(longest_drift,drift)
                    require(drift<1e-8,"Fallback timing drift")
                    fallbacks+=1
                require(len(record["all_actual_models"])==4,"Missing evaluated fallback model")
                if record["outcome"]=="completed":
                    require(record["fallback_command"] is None and record["task_finished_at"]<=5+1e-8,"Incomplete task")
                    if record["arm"]=="brake_resume":
                        require(dwell(prior)>=record["dwell"]-1e-8,"Interrupted or shortened dwell")
                        require(np.linalg.norm(prior.position(5)-[0,0,HOME])<1e-8 and
                                np.linalg.norm(prior.state(5)[1])<1e-8,"Terminal home")
                rows.append(record)
        summary=json.loads((folder/"summary.json").read_text())
        for group in ("known","out_of_bounds"):
            for arm in ("rolling_joint","brake_resume"):
                members=[r for r in rows if r["arm"]==arm and
                         ((r["domain"]!="out_of_bounds")== (group=="known"))]
                if not members:
                    require(summary[group][arm] is None,"Unexpected empty group summary")
                    continue
                count=Counter(r["outcome"] for r in members)
                require(summary[group][arm]["parents"]==len(members),"Independent denominator")
                require(all(summary[group][arm][k]==count[k] for k in
                            ("completed","failed","safe_abort","deferred")),"Outcome recount")
    return dict(status="PASS",independent_parents=len(seen),paired_trajectories=trajectories,
                inspections=inspections,permits=permits,physical_prefixes_checked=prefixes,
                fixed_fallbacks_checked=fallbacks,maximum_lease_drift_s=longest_drift,
                physical_certification=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    print(json.dumps(validate(args.out),indent=2))
