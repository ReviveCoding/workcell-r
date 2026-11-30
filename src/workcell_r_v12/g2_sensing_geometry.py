from __future__ import annotations
from dataclasses import replace, dataclass, fields
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json,math
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.runtime import Observation
import workcell_r_v12.controller as ctrl
from workcell_r_v12.controller import ControllerConfig,evaluate_episode
from workcell_r_v12.state_bounds import StateBuilder
from workcell_r_v10.state_bounds import StateBounds
from workcell_r_v10.state_bounds import EDGE_BOUNDS

CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.));INF=float(np.sqrt(3.)*(.025+.01));PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=False,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CAT,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.02,interval_s=.1,backup_speed=1.6,enforce_compute_budget=False)

def seed(di,i):
 s=np.random.SeedSequence([20261127,1235,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])

def make_overhead(e,seedv,period=.05,latency=.02,error=.02):
 rng=np.random.default_rng(seedv);out=[]
 for j,t in enumerate(np.arange(-.5,5.0+1e-12,period)):
  true=e.obstacle.position([t])[0]
  v=rng.normal(size=3);n=np.linalg.norm(v);v=np.array([1.,0.,0.]) if n==0 else v/n
  noise=v*rng.uniform(0,error)
  out.append(Observation(f'overhead-{j}',float(t),float(t+latency),true+noise,error_radius=error))
 return tuple(out)

@dataclass(frozen=True)
class BoxState(StateBounds):
 def _halfwidth(self,p):
  map_coord=float(np.abs(p.map_influence)@EDGE_BOUNDS)
  return np.full(3,map_coord+float(p.residual_radius)/math.sqrt(3.))
 def distance_lower(self,robot_positions,future_times):
  rp=np.atleast_2d(np.asarray(robot_positions,float));times=np.atleast_1d(np.asarray(future_times,float))
  vals=[]
  vertical=np.maximum(0.,np.abs(rp[:,2])-self.slab_bound)
  for p in self.packets:
   age=times-p.observation.captured_at;hw=self._halfwidth(p);dyn=self.speed_bound*age
   delta=np.maximum(np.abs(rp-p.observation.position)-hw,0.)
   dbox=np.linalg.norm(delta,axis=1)-dyn
   horizontal=np.maximum(0.,np.linalg.norm(delta[:,:2],axis=1)-dyn)
   vals.append(np.maximum(dbox,np.hypot(horizontal,vertical)))
  if self.velocity_balls:
   latest=self.packets[-1];hw=self._halfwidth(latest)
   for vb in self.velocity_balls:
    age=times-vb.at;center=latest.observation.position+age[:,None]*vb.center;dyn=vb.radius*age+.5*self.acceleration_bound*age**2
    delta=np.maximum(np.abs(rp-center)-hw,0.)
    dbox=np.linalg.norm(delta,axis=1)-dyn
    horizontal=np.maximum(0.,np.linalg.norm(delta[:,:2],axis=1)-dyn)
    vals.append(np.maximum(dbox,np.hypot(horizontal,vertical)))
  return np.max(np.asarray(vals),axis=0)

class BoxStateBuilder(StateBuilder):
 def at(self,now):
  b=super().at(now)
  return BoxState(**{f.name:getattr(b,f.name) for f in fields(StateBounds)})

VARIANTS={
 'sphere_base':dict(box=False,sensor=None),
 'box_support':dict(box=True,sensor=None),
 'overhead_20mm':dict(box=False,sensor=(.05,.02,.02)),
 'overhead_10mm':dict(box=False,sensor=(.025,.01,.01)),
 'box_plus_overhead':dict(box=True,sensor=(.05,.02,.02)),
}

def one(x):
 di,d,i,v=x;e=generate_episode(seed(di,i),d,with_labels=False);spec=VARIANTS[v];cfg=ControllerConfig(**BASE,actual_control_delay_s=.1 if d=='out_of_bounds' else .04,actual_retreat_amax=4. if d=='out_of_bounds' else 8.)
 obs=list(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0))
 if spec['sensor']:
  period,latency,error=spec['sensor'];obs.extend(make_overhead(e,seed(di,i)^0xBAD5EED,period,latency,error))
 obs=tuple(sorted(obs,key=lambda o:(o.available_at,o.captured_at,o.capture_id)))
 old=ctrl.StateBuilder
 try:
  if spec['box']:ctrl.StateBuilder=BoxStateBuilder
  r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs)
 finally:ctrl.StateBuilder=old
 return dict(parent=e.seed,domain=d,case=e.case,variant=v,outcome=r['outcome'],started=r['started'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',guards=r['guard_checks'],attempts=r['attempts'],obs=r['observations_used'],min_clearance=r['minimum_margin'])

def run(outdir,per_domain=20,workers=5):
 tasks=[(di,d,i,v) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(per_domain) for v in VARIANTS];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for j,f in enumerate(as_completed([ex.submit(one,t) for t in tasks]),1):rows.append(f.result())
 df=pd.DataFrame(rows).sort_values(['variant','domain','parent']);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby(['variant','domain']).agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean'),mean_obs=('obs','mean')).reset_index();s['completion_rate']=s.completed/s.n;s.to_csv(out/'by_domain.csv',index=False)
 known=df[df.domain!='out_of_bounds'].groupby('variant').agg(n=('parent','count'),completed=('completed','sum'),failed=('failed','sum'),started=('started','sum'),mean_obs=('obs','mean')).reset_index();known['completion_rate']=known.completed/known.n;known=known.sort_values(['completed','variant'],ascending=[False,True]);known.to_csv(out/'known.csv',index=False);(out/'receipt.json').write_text(json.dumps({'known':known.to_dict('records'),'by_domain':s.to_dict('records')},indent=2));print(known.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_sensing_geometry',20,5)
