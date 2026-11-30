from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import numpy as np,pandas as pd,json
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,evaluate_episode
CATALOG=((.04,8.),(.10,8.),(.04,4.),(.10,4.));INF=float(np.sqrt(3.)*(.025+.01));PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
def seed(di,i):
 s=np.random.SeedSequence([20261127,1214,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])
def one(x):
 di,d,i=x;e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CATALOG,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.02,enforce_compute_budget=False,actual_control_delay_s=.1 if d=='out_of_bounds' else .04,actual_retreat_amax=4. if d=='out_of_bounds' else 8.)
 obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+.02,observations_override=obs)
 starts=[t for t in r['trace'] if t['stage']=='start'];mon=[t for t in r['trace'] if t['stage']=='monitor'];return dict(parent=e.seed,domain=d,case=e.case,outcome=r['outcome'],first_abort_reason=r['first_abort_reason'],first_abort_at=r['first_abort_at'],starts=len(starts),monitors=len(mon),first_start_margin=None if not starts else starts[0].get('lower_margin'),last_allowed_monitor_margin=max([t.get('lower_margin',-99) for t in mon if t.get('allowed')],default=np.nan),first_reject_margin=next((t.get('lower_margin') for t in mon if not t.get('allowed')),np.nan),attempts=r['attempts'])
def main():
 tasks=[(di,d,i) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(20)];rows=[]
 with ProcessPoolExecutor(max_workers=5)as ex:
  for f in as_completed([ex.submit(one,t) for t in tasks]):rows.append(f.result())
 df=pd.DataFrame(rows);out=Path('/workspace/scratch/5e23af386ff1/workcell_r_v12/results/g2_diagnostic');out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby(['domain','outcome','first_abort_reason'],dropna=False).agg(n=('parent','count'),median_first_abort=('first_abort_at','median'),median_start_margin=('first_start_margin','median'),median_reject_margin=('first_reject_margin','median')).reset_index();s.to_csv(out/'summary.csv',index=False);print(s.to_string(index=False))
if __name__=='__main__':main()
