"""Software deadline dispatch while a complete fresh planning update runs."""
from pathlib import Path
import json,argparse,sys
from test_priority_timing import observed_deadlines,stats
from actuator_study_protocol import seed_for
from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import planning,supervisor
from workcell_r_v12.global_viability import CFG,ENVELOPE
from workcell_r_v12.contracts import PermitLease
from workcell_r_v12.priority_control import Transport,context
from priority_kernels import Prepared

def main(out):
    results=[];jobs=[]
    for i in range(12):
        episode=generate_episode(seed_for(1614,i%2,i//2),('nominal','joint_shift')[i%2],with_labels=False)
        def job(i=i,stream=episode.observations_for_action(0),dwell=float(episode.dwell)):
            transport=Transport(stream);now=.4;state=transport.at(now,Prepared)
            options=planning.rank_schedules(state,now,dwell,CFG.candidate_speeds,CFG)
            attempted=0;lease=None;plan=None
            for opt in options:
                plan=opt['nominal_plan']
                attempted+=1
                candidate,_=supervisor.evaluate_with_guard(context(state),plan,now,CFG,ENVELOPE)
                if isinstance(candidate,PermitLease):
                    lease=candidate;break
            live=transport.at(now+.02,Prepared)
            permitted=lease is not None and supervisor.permit_is_current(lease,context(live),plan,now+.02)
            results.append(dict(parent=i,candidates=len(options),guards=attempted,model_permission=permitted))
        jobs.append(('sensor_to_dispatch',job))
    rows=observed_deadlines(jobs)
    for r,details in zip(rows,results,strict=True):r.update(details)
    trips=[r for r in rows if r['action']=='fallback']
    summary=dict(software_only=True,parents=len(rows),fired=len(trips),late_planner=sum(r['late_planner'] for r in rows),
        missed=sum(r['late_planner'] and r['action']!='fallback' for r in rows),
        modeled_permits=sum(r['model_permission'] for r in rows),
        timely_permits=sum(r['model_permission'] and r['action']=='cancelled' for r in rows),
        planner_ms=stats([r['planner_ms'] for r in rows]),
        software_dispatch_lateness_ms=stats([r['async_late_ms'] for r in trips]) if trips else None,
        synchronous_lateness_ms=stats([r['synchronous_late_ms'] for r in trips]) if trips else None)
    out.mkdir(parents=True,exist_ok=False)
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    (out/'records.json').write_text(json.dumps(rows,indent=2))
    print(json.dumps(summary),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);main(p.parse_args().out)
