from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json
import numpy as np,pandas as pd
import workcell_r_v12.g2_control_search as cs
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig
from workcell_r_v12.g2_sensing_geometry import BoxStateBuilder
INF=float(np.sqrt(3.)*(.025+.01));BASE=dict(cs.BASE);BASE['geometry_tightening']=False

def seed(di,i):
 s=np.random.SeedSequence([20261127,1248,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])
def one(x):
 di,d,i,box=x;e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(**BASE,actual_control_delay_s=.04,actual_retreat_amax=8.);obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));old=cs.StateBuilder
 try:
  if box:cs.StateBuilder=BoxStateBuilder
  r=cs.run_direct(e,cfg,obs)
 finally:cs.StateBuilder=old
 return dict(parent=e.seed,domain=d,box=box,outcome=r['outcome'],started=r['started'],completed=r['completed'],failed=r['failed'],guards=r['guards'])
def run(outdir,workers=5):
 tasks=[(di,d,i,b) for di,d in enumerate(('nominal','joint_shift')) for i in range(20) for b in (False,True)];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for f in as_completed([ex.submit(one,t) for t in tasks]):rows.append(f.result())
 df=pd.DataFrame(rows);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False);s=df.groupby('box').agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s.to_csv(out/'summary.csv',index=False);(out/'receipt.json').write_text(json.dumps({'summary':s.to_dict('records')},indent=2));print(s.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_box_direct')
