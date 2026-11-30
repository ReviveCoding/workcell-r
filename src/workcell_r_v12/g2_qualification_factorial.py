from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import itertools,json
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,evaluate_episode

CAT4=((.04,8.),(.10,8.),(.04,4.),(.10,4.));FAST=((.04,8.),)
INF=float(np.sqrt(3.)*(.025+.01))
PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,
 enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,
 geometry_tightening=True,early_reject_catalog=True,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,
 max_schedule_candidates=12,task_deadline=5.,horizon=5.,backup_speed=1.6,enforce_compute_budget=False)

def seed(di,i):
 s=np.random.SeedSequence([20261127,1221,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])

def label(bits):
 return ''.join(n if b else '-' for n,b in zip('MAST',bits))

def one(x):
 di,d,i,bits=x;m,a,s,t=bits;e=generate_episode(seed(di,i),d,with_labels=False)
 kw=dict(BASE,obstacle_speed_bound=2.5 if m else 4.,obstacle_acceleration_bound=8. if m else 16.,
         actuator_models=FAST if a else CAT4,planning_budget_s=.005 if t else .02,interval_s=.05 if t else .1,
         actual_control_delay_s=.04,actual_retreat_amax=8.)
 cfg=ControllerConfig(**kw);infl=INF/2 if s else INF
 obs=tuple(replace(o,error_radius=o.error_radius+infl) for o in e.observations_for_action(0))
 r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs)
 return dict(parent=e.seed,domain=d,case=e.case,combo=label(bits),M=m,A=a,S=s,T=t,outcome=r['outcome'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',started=r['started'],guards=r['guard_checks'],attempts=r['attempts'],min_clearance=r['minimum_margin'])

def run(outdir,per_domain=20,workers=5):
 tasks=[(di,d,i,b) for di,d in enumerate(('nominal','joint_shift')) for i in range(per_domain) for b in itertools.product((0,1),repeat=4)]
 rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for j,f in enumerate(as_completed([ex.submit(one,t) for t in tasks]),1):
   rows.append(f.result())
   if j%160==0: print(json.dumps({'done':j,'total':len(tasks)}),flush=True)
 df=pd.DataFrame(rows).sort_values(['combo','domain','parent']);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby(['combo','M','A','S','T']).agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s=s.sort_values(['completed','combo'],ascending=[False,True]);s.to_csv(out/'summary.csv',index=False)
 # per-domain
 sd=df.groupby(['combo','domain']).agg(n=('parent','count'),completed=('completed','sum'),failed=('failed','sum')).reset_index();sd['completion_rate']=sd.completed/sd.n;sd.to_csv(out/'by_domain.csv',index=False)
 (out/'receipt.json').write_text(json.dumps({'n':len(df),'per_domain':per_domain,'summary':s.to_dict('records')},indent=2))
 print(s.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_qualification_factorial',20,5)
