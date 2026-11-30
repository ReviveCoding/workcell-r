from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import json
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,guard_candidate
from workcell_r_v12.planning import phase_nominal_robot
from workcell_r_v12.state_bounds import StateBuilder
from workcell_r_v12.g2_sensing_geometry import BoxStateBuilder
INF=float(np.sqrt(3.)*(.025+.01));CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
BASE=dict(obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CAT,planning_budget_s=.02,interval_s=.1,backup_speed=1.6,horizon=5.,task_deadline=5.,geometry_tightening=False,early_reject_catalog=False)
def seed(di,i):
 s=np.random.SeedSequence([20261127,1250,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])
def one(di,d,i):
 e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(**BASE);obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));now=float(e.query_starts[0])+.02;release=now+.02;plan=phase_nominal_robot(release,float(e.dwell),5.,.9,8.,.8,1.6);rows=[]
 for name,B in [('sphere',StateBuilder),('box',BoxStateBuilder)]:
  st=B(obs,enable_cache=True,speed_bound=4.,acceleration_bound=16.,slab_bound=.08,joint=True,shared_map=True,max_history=10).at(now);a=guard_candidate(plan,now,st,cfg,adaptive=True);rows.append(dict(parent=e.seed,domain=d,case=e.case,support=name,allowed=a['allowed'],margin=a['lower_margin'],reason=a['reason']))
 return rows
def run(outdir):
 rows=[]
 for di,d in enumerate(('nominal','joint_shift')):
  for i in range(20):
   rows+=one(di,d,i)
 df=pd.DataFrame(rows);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 p=df.pivot(index=['domain','parent'],columns='support',values=['allowed','margin']);rec=[]
 for idx,r in p.iterrows():
  rec.append(dict(domain=idx[0],parent=idx[1],sphere_allowed=bool(r[('allowed','sphere')]),box_allowed=bool(r[('allowed','box')]),sphere_margin=float(r[('margin','sphere')]),box_margin=float(r[('margin','box')]),margin_gain=float(r[('margin','box')]-r[('margin','sphere')])))
 z=pd.DataFrame(rec);z.to_csv(out/'paired.csv',index=False)
 summary={'n':len(z),'sphere_allowed':int(z.sphere_allowed.sum()),'box_allowed':int(z.box_allowed.sum()),'median_margin_gain':float(z.margin_gain.median()),'max_margin_gain':float(z.margin_gain.max()),'min_margin_gain':float(z.margin_gain.min())}
 (out/'receipt.json').write_text(json.dumps(summary,indent=2));print(summary)
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_box_guard_diagnostic')
