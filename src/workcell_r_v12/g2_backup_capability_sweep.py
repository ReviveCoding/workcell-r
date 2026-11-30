from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,evaluate_episode
CAT4=((.04,8.),(.10,8.),(.04,4.),(.10,4.));FAST=((.04,8.),);INF=float(np.sqrt(3.)*(.025+.01))
def seed(di,i):
 s=np.random.SeedSequence([20261127,1255,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])
def variants():
 out={}
 for catn,cat in [('catalog4',CAT4),('fast',FAST)]:
  for b in (1.6,2.0,2.4,3.2,4.0):
   for timing,pb,iv in [('base',.02,.1),('fast',.005,.05),('ultra',.003,.025)]:
    out[f'{catn}_b{b:g}_{timing}']=dict(actuator_models=cat,backup_speed=b,planning_budget_s=pb,interval_s=iv)
 return out
V=variants()
def one(x):
 di,d,i,v=x;e=generate_episode(seed(di,i),d,with_labels=False);sp=V[v];candidate_speeds=tuple(x for x in (.8,.6) if x<=sp['backup_speed']);profiles=tuple((a,u) for a in candidate_speeds for u in (.6,.8,1.,1.2,1.6,2.0,2.4,3.2,4.0) if u<=sp['backup_speed'] and (a,u) not in tuple((q,q) for q in candidate_speeds));cfg=ControllerConfig(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,candidate_speeds=candidate_speeds,phase_speed_profiles=profiles,max_schedule_candidates=16,task_deadline=5.,horizon=5.,nominal_amax=8.,enforce_compute_budget=False,actual_control_delay_s=.04,actual_retreat_amax=8.,**sp);obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs);return dict(parent=e.seed,domain=d,case=e.case,variant=v,outcome=r['outcome'],started=r['started'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',guards=r['guard_checks'],attempts=r['attempts'])
def run(outdir,per_domain=10,workers=5):
 tasks=[(di,d,i,v) for di,d in enumerate(('nominal','joint_shift')) for i in range(per_domain) for v in V];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for j,f in enumerate(as_completed([ex.submit(one,t) for t in tasks]),1):
   rows.append(f.result())
   if j%150==0:print(json.dumps({'done':j,'total':len(tasks)}),flush=True)
 df=pd.DataFrame(rows);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False);s=df.groupby('variant').agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s=s.sort_values(['completed','variant'],ascending=[False,True]);s.to_csv(out/'summary.csv',index=False);(out/'receipt.json').write_text(json.dumps({'summary':s.to_dict('records')},indent=2));print(s.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_backup_capability_sweep')
