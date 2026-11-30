from __future__ import annotations
from dataclasses import replace
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import numpy as np, pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig, evaluate_episode
CATALOG=((.04,8.),(.10,8.),(.04,4.),(.10,4.)); INF=float(np.sqrt(3.)*(.025+.01))
PROFILES=tuple((d,u) for d in (.6,.8) for u in (.6,.8,1.0,1.2,1.6) if (d,u) not in ((.6,.6),(.8,.8)))
def seed(di,i):
 s=np.random.SeedSequence([20261127,1212,di,i]).generate_state(2,dtype=np.uint32);return (int(s[0])<<31)^int(s[1])
def task(x):
 di,domain,i=x;e=generate_episode(seed(di,i),domain,with_labels=False)
 cfg=ControllerConfig(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CATALOG,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.02,enforce_compute_budget=False,actual_control_delay_s=.10 if domain=='out_of_bounds' else .04,actual_retreat_amax=4. if domain=='out_of_bounds' else 8.)
 obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0))
 r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+.02,observations_override=obs)
 return dict(parent=e.seed,domain=domain,case=e.case,outcome=r['outcome'],started=r['started'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',obs=r['observations_used'],guards=r['guard_checks'],attempts=r['attempts'])
def main():
 out=Path('/workspace/scratch/5e23af386ff1/workcell_r_v12/results/g2_quick');out.mkdir(parents=True,exist_ok=True)
 tasks=[(di,d,i) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(60)]
 rows=[]
 with ProcessPoolExecutor(max_workers=5) as ex:
  for j,f in enumerate(as_completed([ex.submit(task,t) for t in tasks]),1):
   rows.append(f.result())
   if j%20==0:
    pd.DataFrame(rows).to_csv(out/'partial.csv',index=False);print(json.dumps({'done':j}),flush=True)
 df=pd.DataFrame(rows);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby('domain').agg(parents=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),deferred=('outcome',lambda x:(x=='deferred').sum())).reset_index();s['completion_rate']=s.completed/s.parents;s.to_csv(out/'summary.csv',index=False)
 known=df[df.domain!='out_of_bounds']; receipt={'summary':s.to_dict('records'),'known_completion':int(known.completed.sum()),'known_n':len(known),'known_rate':float(known.completed.mean()),'all_completion':int(df.completed.sum()),'all_n':len(df),'all_rate':float(df.completed.mean())};(out/'receipt.json').write_text(json.dumps(receipt,indent=2));print(s.to_string(index=False));print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
