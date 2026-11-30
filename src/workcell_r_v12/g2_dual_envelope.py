from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json,math
import numpy as np,pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import retreat_robot
import workcell_r_v12.controller as ctrl
from workcell_r_v12.controller import ControllerConfig,evaluate_episode

CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.));INF=float(np.sqrt(3.)*(.025+.01));PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=2.5,obstacle_acceleration_bound=8.,actuator_models=CAT,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.02,interval_s=.1,backup_speed=1.6,enforce_compute_budget=False)

def seed(di,i):
 s=np.random.SeedSequence([20261127,1241,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])

def dual_distance(state,rp,times,grace,op_v=2.5,op_a=8.,fault_v=4.,fault_a=16.):
 base=state.distance_lower(rp,times);dt=np.maximum(0.,np.asarray(times)-state.now-grace)
 # Extra outer-set growth once the independently qualified operational mode may fail.
 extra=(fault_v-op_v)*dt+.5*(fault_a-op_a)*dt**2
 return base-extra

def dual_speed(state,times,grace,op_v=2.5,op_a=8.,fault_v=4.,fault_a=16.):
 dt=np.maximum(0.,np.asarray(times)-state.now)
 pre=np.minimum(op_v, ctrl.obstacle_speed_upper(state,np.asarray(times)))
 return np.where(dt<=grace,pre,np.minimum(fault_v,op_v+fault_a*(dt-grace)))

def bounds_cells(robot,knots,state,cfg,grace):
 mid=(knots[:-1]+knots[1:])/2;half=np.diff(knots)/2;p,_,_=robot.state(mid);_,vl,_=robot.state(knots[:-1]);_,vr,_=robot.state(knots[1:]);rs=np.maximum(np.linalg.norm(vl,axis=1),np.linalg.norm(vr,axis=1));dist=dual_distance(state,p,mid,grace);os=dual_speed(state,mid,grace);return dist-(rs+os)*half-cfg.radius

def continuous(robot,begin,end,state,cfg,grace,adaptive=True):
 if end<=begin+1e-12:return {'lower_margin':cfg.home_z-cfg.obstacle_z_bound-cfg.radius,'cells':0,'refined_cells':0,'refinement_rounds':0}
 count=max(1,int(math.ceil((end-begin)/cfg.coarse_step_s)));knots=np.unique(np.r_[np.linspace(begin,end,count+1),robot.knots[(robot.knots>begin)&(robot.knots<end)]]);lower=bounds_cells(robot,knots,state,cfg,grace);refined=0;rounds=0
 if adaptive:
  for _ in range(cfg.max_refinement_rounds):
   amb=(lower<cfg.required_margin)&(np.diff(knots)>cfg.fine_step_s+1e-12)
   if not np.any(amb):break
   mids=(knots[:-1]+knots[1:])/2;refined+=int(amb.sum());rounds+=1;oldk,oldl=knots,lower;knots=np.sort(np.r_[knots,mids[amb]]);nm=(knots[:-1]+knots[1:])/2;parent=np.clip(np.searchsorted(oldk,nm,side='right')-1,0,len(oldl)-1);lower=np.maximum(bounds_cells(robot,knots,state,cfg,grace),oldl[parent])
 return {'lower_margin':float(lower.min()),'cells':len(lower),'refined_cells':refined,'refinement_rounds':rounds}

def dual_guard(plan,now,state,cfg,grace,adaptive=True):
 if not state.valid:return {'allowed':False,'lower_margin':None,'reason':state.reason,'actuator_bounds':[],'cells':0,'refined_cells':0,'catalog_evaluated':0,'catalog_total':len(cfg.actuator_models),'exhaustive':False}
 records=[];command_at=now+2*cfg.planning_budget_s+cfg.interval_s
 for delay,acc in cfg.actuator_models:
  applied=min(cfg.horizon,command_at+delay)
  try:backup,home=retreat_robot(plan,applied,horizon=cfg.horizon,home_z=cfg.home_z,amax=acc,vmax=cfg.backup_speed)
  except ValueError:return {'allowed':False,'lower_margin':None,'reason':'backup_exceeds_defined_horizon','actuator_bounds':records,'cells':sum(x['cells'] for x in records),'refined_cells':sum(x['refined_cells'] for x in records),'catalog_evaluated':len(records)+1,'catalog_total':len(cfg.actuator_models),'exhaustive':False}
  val=continuous(backup,now,max(now,home),state,cfg,grace,adaptive);records.append({'delay':delay,'amax':acc,'applied_at':applied,'home_at':home,**val})
  if cfg.early_reject_catalog and val['lower_margin']<cfg.required_margin:return {'allowed':False,'lower_margin':val['lower_margin'],'reason':'clearance_bound','actuator_bounds':records,'cells':sum(x['cells'] for x in records),'refined_cells':sum(x['refined_cells'] for x in records),'catalog_evaluated':len(records),'catalog_total':len(cfg.actuator_models),'exhaustive':len(records)==len(cfg.actuator_models)}
 lower=min(x['lower_margin'] for x in records);return {'allowed':lower>=cfg.required_margin,'lower_margin':lower,'reason':'approved' if lower>=cfg.required_margin else 'clearance_bound','actuator_bounds':records,'cells':sum(x['cells'] for x in records),'refined_cells':sum(x['refined_cells'] for x in records),'catalog_evaluated':len(records),'catalog_total':len(cfg.actuator_models),'exhaustive':True}

GRACES=(0.,.05,.1,.2,.4)
def one(x):
 di,d,i,g=x;e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(**BASE,actual_control_delay_s=.1 if d=='out_of_bounds' else .04,actual_retreat_amax=4. if d=='out_of_bounds' else 8.);obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));old=ctrl.guard_candidate
 try:
  ctrl.guard_candidate=lambda plan,now,state,config,adaptive=True:dual_guard(plan,now,state,config,g,adaptive)
  r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+cfg.planning_budget_s,observations_override=obs)
 finally:ctrl.guard_candidate=old
 return dict(parent=e.seed,domain=d,case=e.case,grace=g,outcome=r['outcome'],started=r['started'],completed=r['outcome']=='completed',failed=r['outcome']=='failed',guards=r['guard_checks'],attempts=r['attempts'])
def run(outdir,per_domain=20,workers=5):
 tasks=[(di,d,i,g) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(per_domain) for g in GRACES];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for f in as_completed([ex.submit(one,t) for t in tasks]):rows.append(f.result())
 df=pd.DataFrame(rows).sort_values(['grace','domain','parent']);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False);s=df.groupby(['grace','domain']).agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('outcome',lambda x:(x=='safe_abort').sum()),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s.to_csv(out/'by_domain.csv',index=False);known=df[df.domain!='out_of_bounds'].groupby('grace').agg(n=('parent','count'),completed=('completed','sum'),failed=('failed','sum'),started=('started','sum')).reset_index();known['completion_rate']=known.completed/known.n;known.to_csv(out/'known.csv',index=False);(out/'receipt.json').write_text(json.dumps({'known':known.to_dict('records'),'by_domain':s.to_dict('records'),'scope':'synthetic transition-contract proxy, not a physical qualification'},indent=2));print(known.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_dual_envelope',20,5)
