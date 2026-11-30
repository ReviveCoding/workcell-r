from __future__ import annotations
from pathlib import Path
import json, math
import numpy as np, pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import continuous_clearance
from workcell_r_v12.planning import phase_nominal_robot, duration_for
from workcell_r_v12.controller import ControllerConfig

PROFILES=tuple((d,u) for d in (.6,.8) for u in (.6,.8,1.0,1.2,1.6))
CFG=ControllerConfig(horizon=5.,task_deadline=5.,candidate_speeds=(.6,.8),phase_speed_profiles=tuple(p for p in PROFILES if p not in ((.6,.6),(.8,.8))))

def seed(di,i):
 s=np.random.SeedSequence([20261127,1213,di,i]).generate_state(2,dtype=np.uint32);return (int(s[0])<<31)^int(s[1])

def candidates(e):
 earliest=float(e.query_starts[0])+.02
 for profile in PROFILES:
  dur=duration_for(profile,e.dwell,CFG);latest=CFG.task_deadline-dur
  if latest<earliest-1e-12:continue
  vals=list(np.arange(earliest,latest+1e-10,.1))
  if not vals or abs(vals[-1]-latest)>1e-8:vals.append(latest)
  for release in vals:
   yield release,profile,phase_nominal_robot(release,e.dwell,CFG.horizon,CFG.home_z,CFG.nominal_amax,*profile)

def main():
 out=Path('/workspace/scratch/5e23af386ff1/workcell_r_v12/results/g2_hindsight');out.mkdir(parents=True,exist_ok=True)
 rows=[]
 for di,domain in enumerate(('nominal','joint_shift','out_of_bounds')):
  for i in range(200):
   e=generate_episode(seed(di,i),domain,with_labels=False)
   kin=0;safe=0;best=None;best_margin=-1e9
   for release,profile,plan in candidates(e):
    kin+=1
    sc=continuous_clearance(plan,e.obstacle,0.,CFG.horizon,CFG.radius)
    if sc['minimum_margin']>best_margin:best_margin=sc['minimum_margin'];best=(release,profile)
    if not sc['failed']:safe+=1
   rows.append(dict(parent=e.seed,domain=domain,case=e.case,candidates=kin,hindsight_safe_candidates=safe,hindsight_any=safe>0,best_true_margin=best_margin,best_release=None if best is None else best[0],best_down=None if best is None else best[1][0],best_up=None if best is None else best[1][1]))
  print(domain,'done')
 df=pd.DataFrame(rows);df.to_csv(out/'hindsight_rows.csv',index=False)
 s=df.groupby('domain').agg(parents=('parent','count'),any_safe=('hindsight_any','sum'),mean_safe_candidates=('hindsight_safe_candidates','mean'),median_safe_candidates=('hindsight_safe_candidates','median')).reset_index();s['any_safe_rate']=s.any_safe/s.parents;s.to_csv(out/'summary.csv',index=False)
 print(s.to_string(index=False));(out/'receipt.json').write_text(json.dumps({'profiles':PROFILES,'grid_s':.1,'summary':s.to_dict('records'),'scope':'hindsight diagnostic uses future truth and is not an online policy'},indent=2))
if __name__=='__main__':main()
