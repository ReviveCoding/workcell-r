from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,evaluate_episode
CAT=((.04,8.),);INF=float(np.sqrt(3.)*(.025+.01));PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=2.5,obstacle_acceleration_bound=8.,actuator_models=CAT,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.005,interval_s=.05,backup_speed=1.6,enforce_compute_budget=False)

def seed(di,i):
 s=np.random.SeedSequence([20261127,1226,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])
def one(x):
 di,d,i,arm=x;e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(**BASE,actual_control_delay_s=.1 if d=='out_of_bounds' else .04,actual_retreat_amax=4. if d=='out_of_bounds' else 8.);infl=INF if arm=='MA-T' else INF/2;obs=tuple(replace(o,error_radius=o.error_radius+infl) for o in e.observations_for_action(0));r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs);return dict(parent=e.seed,domain=d,case=e.case,arm=arm,outcome=r['outcome'],started=r['started'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',guards=r['guard_checks'],attempts=r['attempts'],actual_actuator_in_catalog=r['actual_actuator_in_catalog'])
def run(outdir,workers=5):
 tasks=[(di,d,i,a) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(200) for a in ('MA-T','MAST')];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for j,f in enumerate(as_completed([ex.submit(one,t) for t in tasks]),1):
   rows.append(f.result())
   if j%200==0: print(json.dumps({'done':j,'total':len(tasks)}),flush=True)
 df=pd.DataFrame(rows).sort_values(['arm','domain','parent']);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby(['arm','domain']).agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s.to_csv(out/'by_domain.csv',index=False)
 known=df[df.domain!='out_of_bounds'].groupby('arm').agg(n=('parent','count'),completed=('completed','sum'),failed=('failed','sum'),started=('started','sum')).reset_index();known['completion_rate']=known.completed/known.n
 allx=df.groupby('arm').agg(n=('parent','count'),completed=('completed','sum'),failed=('failed','sum')).reset_index();allx['completion_rate']=allx.completed/allx.n
 known.to_csv(out/'known.csv',index=False);allx.to_csv(out/'all.csv',index=False)
 receipt={'known':known.to_dict('records'),'all':allx.to_dict('records'),'by_domain':s.to_dict('records'),'thresholds':{'known_min':20,'all_min':30}};(out/'receipt.json').write_text(json.dumps(receipt,indent=2));print(known.to_string(index=False));print(allx.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_formal_qualified')
